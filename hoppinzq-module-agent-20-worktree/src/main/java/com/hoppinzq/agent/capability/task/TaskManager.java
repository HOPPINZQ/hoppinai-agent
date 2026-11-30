package com.hoppinzq.agent.capability.task;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hoppinzq.agent.constant.AIConstants;

import lombok.extern.slf4j.Slf4j;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.*;
import java.util.stream.Collectors;

/**
 * 任务管理器
 *
 * 核心功能：
 * 1. 任务持久化到磁盘（.tasks目录）
 * 2. 依赖关系管理（blockedBy和blocks）
 * 3. 状态管理（pending -> in_progress -> completed）
 * 4. 依赖解析（完成任务时自动解除依赖）
 *
 * @author hoppinzq
 */
@Slf4j
public class TaskManager {
    private final Path tasksDir;
    private int nextId;
    private final ObjectMapper mapper;
    /** 内存级 taskWorktrees 映射：taskId -> worktree 名字。 */
    private final java.util.concurrent.ConcurrentHashMap<Integer, String> taskWorktrees = new java.util.concurrent.ConcurrentHashMap<>();

    public TaskManager() {
        this.tasksDir = Paths.get(AIConstants.ROOT, ".tasks");
        this.mapper = new ObjectMapper();
        try {
            Files.createDirectories(tasksDir);
        } catch (IOException e) {
            log.error("创建任务目录失败", e);
        }
        this.nextId = findMaxId() + 1;
    }

    /** 把 worktree 名字绑定到某个 task（worktree 模块用）。 */
    public void setWorktree(int taskId, String worktreeName) {
        taskWorktrees.put(taskId, worktreeName);
    }

    /** 查询 task 绑定的 worktree 名字；未绑定返回 null。 */
    public String getWorktree(int taskId) {
        return taskWorktrees.get(taskId);
    }

    /**
     * 查找当前最大的任务ID
     */
    private int findMaxId() {
        try (java.util.stream.Stream<Path> paths = Files.list(tasksDir)) {
            return paths
                .filter(p -> p.getFileName().toString().startsWith("task_"))
                .filter(p -> p.getFileName().toString().endsWith(".json"))
                .map(p -> {
                    String filename = p.getFileName().toString();
                    String idStr = filename.substring(5, filename.length() - 5); // task_{id}.json
                    try {
                        return Integer.parseInt(idStr);
                    } catch (NumberFormatException e) {
                        return 0;
                    }
                })
                .max(Integer::compareTo)
                .orElse(0);
        } catch (IOException e) {
            return 0;
        }
    }

    /**
     * 创建新任务
     */
    public String createTask(String subject, String description) {
        TaskInput task = new TaskInput();
        task.setId(nextId++);
        task.setSubject(subject);
        task.setDescription(description != null ? description : "");
        task.setStatus("pending");

        saveTask(task);
        log.info("创建任务 #{}: {}", task.getId(), task.getSubject());

        return taskToJson(task);
    }

    /**
     * 获取任务详情
     */
    public String getTask(int taskId) {
        TaskInput task = loadTask(taskId);
        return taskToJson(task);
    }

    /**
     * 更新任务
     */
    public String updateTask(int taskId, String status, List<Integer> addBlockedBy, List<Integer> addBlocks) {
        TaskInput task = loadTask(taskId);

        // 更新状态
        if (status != null && !status.isEmpty()) {
            if (!isValidStatus(status)) {
                throw new IllegalArgumentException("无效的任务状态: " + status);
            }
            task.setStatus(status);

            // 如果任务完成，清除依赖关系
            if ("completed".equals(status)) {
                clearDependency(taskId);
            }
        }

        // 添加阻塞依赖
        if (addBlockedBy != null && !addBlockedBy.isEmpty()) {
            // 环检测（上游 711249e）：被依赖的任务不能（传递地）依赖本任务，否则互相阻塞
            for (Integer depId : addBlockedBy) {
                if (depId != null && dependsOnTask(depId, taskId)) {
                    return "错误: 任务 #" + depId + " 已（传递）依赖任务 #" + taskId + "，添加该依赖将形成循环";
                }
            }
            Set<Integer> uniqueBlockedBy = new HashSet<>(task.getBlockedBy());
            uniqueBlockedBy.addAll(addBlockedBy);
            task.setBlockedBy(new ArrayList<>(uniqueBlockedBy));
        }

        // 添加阻塞的任务
        if (addBlocks != null && !addBlocks.isEmpty()) {
            Set<Integer> uniqueBlocks = new HashSet<>(task.getBlocks());
            uniqueBlocks.addAll(addBlocks);
            task.setBlocks(new ArrayList<>(uniqueBlocks));

            // 双向更新：更新被阻塞任务的blockedBy列表
            for (Integer blockedId : addBlocks) {
                try {
                    TaskInput blockedTask = loadTask(blockedId);
                    if (!blockedTask.getBlockedBy().contains(taskId)) {
                        blockedTask.getBlockedBy().add(taskId);
                        saveTask(blockedTask);
                    }
                } catch (Exception e) {
                    log.warn("更新被阻塞任务 #{} 失败", blockedId);
                }
            }
        }

        saveTask(task);
        return taskToJson(task);
    }

    /**
     * 列出所有任务
     */
    public String listAllTasks() {
        try (java.util.stream.Stream<Path> paths = Files.list(tasksDir)) {
            List<TaskInput> tasks = paths
                .filter(p -> p.getFileName().toString().startsWith("task_"))
                .filter(p -> p.getFileName().toString().endsWith(".json"))
                .map(this::loadTaskFromFile)
                .sorted(Comparator.comparingInt(TaskInput::getId))
                .toList();

            if (tasks.isEmpty()) {
                return "暂无任务。";
            }

            return tasks.stream()
                .map(TaskInput::getDisplayString)
                .collect(Collectors.joining("\n"));
        } catch (IOException e) {
            return "列出任务时出错: " + e.getMessage();
        }
    }

    /**
     * 清除依赖关系（当任务完成时）
     */
    private void clearDependency(int completedId) {
        try (java.util.stream.Stream<Path> paths = Files.list(tasksDir)) {
            paths
                .filter(p -> p.getFileName().toString().startsWith("task_"))
                .filter(p -> p.getFileName().toString().endsWith(".json"))
                .forEach(p -> {
                    try {
                        TaskInput task = loadTaskFromFile(p);
                        if (task.getBlockedBy().contains(completedId)) {
                            task.getBlockedBy().remove(Integer.valueOf(completedId));
                            saveTask(task);
                            log.info("解除任务 #{} 的阻塞，前置任务 #{} 已完成", task.getId(), completedId);
                        }
                    } catch (Exception e) {
                        log.warn("清除任务依赖失败", e);
                    }
                });
        } catch (IOException e) {
            log.error("清除依赖关系失败", e);
        }
    }

    /**
     * 加载任务
     */
    private TaskInput loadTask(int taskId) {
        Path taskPath = tasksDir.resolve("task_" + taskId + ".json");
        if (!Files.exists(taskPath)) {
            throw new IllegalArgumentException("任务 " + taskId + " 未找到");
        }
        return loadTaskFromFile(taskPath);
    }

    /**
     * 从文件加载任务
     */
    private TaskInput loadTaskFromFile(Path path) {
        try {
            return mapper.readValue(path.toFile(), TaskInput.class);
        } catch (IOException e) {
            log.error("从文件加载任务失败: {}", path, e);
            throw new RuntimeException("加载任务失败", e);
        }
    }

    /**
     * 保存任务
     */
    private void saveTask(TaskInput task) {
        Path taskPath = tasksDir.resolve("task_" + task.getId() + ".json");
        try {
            mapper.writerWithDefaultPrettyPrinter().writeValue(taskPath.toFile(), task);
        } catch (IOException e) {
            log.error("保存任务 #{} 失败", task.getId(), e);
            throw new RuntimeException("保存任务失败", e);
        }
    }

    /**
     * 将任务转换为JSON字符串
     */
    private String taskToJson(TaskInput task) {
        try {
            return mapper.writerWithDefaultPrettyPrinter().writeValueAsString(task);
        } catch (IOException e) {
            return "{ \"error\": \"序列化任务失败\" }";
        }
    }

    /**
     * 验证状态是否有效
     */
    private boolean isValidStatus(String status) {
        return "pending".equals(status) || "in_progress".equals(status) || "completed".equals(status);
    }

    /**
     * 获取可运行的任务（没有被阻塞的pending任务）
     */
    public List<TaskInput> getReadyTasks() {
        try (java.util.stream.Stream<Path> paths = Files.list(tasksDir)) {
            return paths
                .filter(p -> p.getFileName().toString().startsWith("task_"))
                .filter(p -> p.getFileName().toString().endsWith(".json"))
                .map(this::loadTaskFromFile)
                .filter(t -> "pending".equals(t.getStatus()))
                .filter(t -> t.getBlockedBy().isEmpty())
                .sorted(Comparator.comparingInt(TaskInput::getId))
                .collect(Collectors.toList());
        } catch (IOException e) {
            return Collections.emptyList();
        }
    }

    /**
     * 获取任务数量
     */
    public int getTaskCount() {
        try (java.util.stream.Stream<Path> paths = Files.list(tasksDir)) {
            return (int) paths
                .filter(p -> p.getFileName().toString().startsWith("task_"))
                .filter(p -> p.getFileName().toString().endsWith(".json"))
                .count();
        } catch (IOException e) {
            return 0;
        }
    }

    // ========================= 自治模块新增 =========================

    /**
     * 让 teammate 认领一个任务。状态置为 in_progress，写上 owner。
     *
     * @param taskId 任务 id
     * @param owner  认领者名字（teammate name）
     * @return 认领后的任务 JSON
     */
    public String claimTask(int taskId, String owner) {
        TaskInput task = loadTask(taskId);
        if (!"pending".equals(task.getStatus()) && !"in_progress".equals(task.getStatus())) {
            throw new IllegalStateException("任务 #" + taskId + " 当前状态=" + task.getStatus()
                    + "，无法被认领");
        }
        if (task.getOwner() != null && !task.getOwner().isEmpty()
                && !task.getOwner().equals(owner)) {
            throw new IllegalStateException("任务 #" + taskId + " 已被 " + task.getOwner() + " 认领");
        }
        task.setStatus("in_progress");
        task.setOwner(owner == null ? "" : owner);
        saveTask(task);
        log.info("teammate={} 认领任务 #{}", owner, taskId);
        return taskToJson(task);
    }

    /**
     * 完成任务的快捷方法（等价于 updateTask(taskId, "completed", null, null)）。
     *
     * @param taskId 任务 id
     * @return 完成后的任务 JSON
     */
    public String completeTask(int taskId) {
        return updateTask(taskId, "completed", null, null);
    }

    /**
     * 扫描所有可被认领的任务：
     * <ul>
     *   <li>status=pending</li>
     *   <li>blockedBy 为空（依赖已全部完成）</li>
     *   <li>owner 为空（尚未被任何 teammate 认领）</li>
     * </ul>
     * 主要供 IdlePoller / AutoClaimer 使用。
     */
    public List<TaskInput> scanUnclaimedTasks() {
        try (java.util.stream.Stream<Path> paths = Files.list(tasksDir)) {
            return paths
                    .filter(p -> p.getFileName().toString().startsWith("task_"))
                    .filter(p -> p.getFileName().toString().endsWith(".json"))
                    .map(this::loadTaskFromFile)
                    .filter(t -> "pending".equals(t.getStatus()))
                    .filter(t -> t.getBlockedBy() == null || t.getBlockedBy().isEmpty())
                    .filter(t -> t.getOwner() == null || t.getOwner().isEmpty())
                    .sorted(Comparator.comparingInt(TaskInput::getId))
                    .collect(Collectors.toList());
        } catch (IOException e) {
            log.warn("扫描未认领任务失败", e);
            return Collections.emptyList();
        }
    }

    /**
     * 判断 fromId 是否（传递地）依赖 toId——用于 updateTask 的循环依赖检测
     * （上游 711249e：任务 ID 由运行时生成，模型可能无意中建出 A->B->A 的环）。
     */
    private boolean dependsOnTask(int fromId, int toId) {
        java.util.ArrayDeque<Integer> pending = new java.util.ArrayDeque<>();
        java.util.HashSet<Integer> visited = new java.util.HashSet<>();
        pending.push(fromId);
        while (!pending.isEmpty()) {
            int current = pending.pop();
            if (current == toId) {
                return true;
            }
            if (!visited.add(current)) {
                continue;
            }
            try {
                pending.addAll(loadTask(current).getBlockedBy());
            } catch (Exception ignore) {
                // 任务不存在等异常按"无依赖"处理
            }
        }
        return false;
    }
}
