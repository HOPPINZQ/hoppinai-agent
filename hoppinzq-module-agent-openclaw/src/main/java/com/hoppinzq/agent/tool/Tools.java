package com.hoppinzq.agent.tool;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.hoppinzq.agent.base.SubAgent;
import com.hoppinzq.agent.base.WebZQAgent;
import com.hoppinzq.agent.constant.AIConstants;
import com.hoppinzq.agent.tool.schema.*;
import com.hoppinzq.agent.tool.search.JavaContentSearcher;
import com.hoppinzq.agent.tool.search.RipgrepLocator;
import com.hoppinzq.agent.tool.skill.SkillLoader;
import com.hoppinzq.agent.tool.util.FileExclusionHelper;
import lombok.extern.slf4j.Slf4j;

import java.io.BufferedReader;
import java.io.File;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Set;
import java.util.stream.Stream;

import static com.hoppinzq.agent.constant.AIConstants.*;

/**
 * 工具方法集合类
 * <p>
 * 提供各种工具的具体实现方法，包括文件操作、命令执行、内容搜索、任务管理等。
 * 每个方法都对应一个工具定义，接收JSON格式的输入参数，返回执行结果。
 * </p>
 *
 * @author hoppinzq
 */
@Slf4j
public class Tools {
    // ============================== manager 注入 ==============================
    // 21-comprehensive 风格：manager 实例由宿主（Spring 装配处）注入，工具经 getter 惰性获取。
    // 替代旧版 WebZQAgent 静态字段直连——工具定义（静态字段）解引用 null 接收者会在
    // <clinit> 直接 NPE，注入式获取把依赖推迟到工具真正被调用时。

    private static volatile com.hoppinzq.agent.tool.manager.TodoManager TODO_MANAGER;
    private static volatile com.hoppinzq.agent.tool.task.TaskManager TASK_MANAGER;
    private static volatile com.hoppinzq.agent.tool.background.BackgroundManager BACKGROUND_MANAGER;
    private static volatile com.hoppinzq.agent.tool.compact.ContextCompactor COMPACTOR;
    private static volatile com.hoppinzq.agent.tool.skill.SkillLoader SKILL_LOADER;

    /** 手动压缩请求标记：compact 工具置位，agent 循环消费后清零 */
    public static volatile boolean manualCompactRequested = false;

    /** 宿主装配入口：一次注入全部 manager（任一可为 null，对应工具调用时返回错误提示） */
    public static void setManagers(com.hoppinzq.agent.tool.manager.TodoManager todo,
                                   com.hoppinzq.agent.tool.task.TaskManager task,
                                   com.hoppinzq.agent.tool.background.BackgroundManager background,
                                   com.hoppinzq.agent.tool.compact.ContextCompactor compactor,
                                   com.hoppinzq.agent.tool.skill.SkillLoader skillLoader) {
        TODO_MANAGER = todo;
        TASK_MANAGER = task;
        BACKGROUND_MANAGER = background;
        COMPACTOR = compactor;
        SKILL_LOADER = skillLoader;
    }

    public static com.hoppinzq.agent.tool.manager.TodoManager getTodoManager() {
        return TODO_MANAGER;
    }

    public static com.hoppinzq.agent.tool.task.TaskManager getTaskManager() {
        return TASK_MANAGER;
    }

    public static com.hoppinzq.agent.tool.background.BackgroundManager getBackgroundManager() {
        return BACKGROUND_MANAGER;
    }

    public static com.hoppinzq.agent.tool.compact.ContextCompactor getCompactor() {
        return COMPACTOR;
    }

    public static com.hoppinzq.agent.tool.skill.SkillLoader getSkillLoader() {
        return SKILL_LOADER;
    }

    // ============================== 基座工具（06 权威源字节同步） ==============================

    /**
     * 读取指定文件内容，支持./../相对路径
     *
     * @param input
     * @return
     */
    public static String readFile(String input) {
        try {
            ReadFileInput readFileInput = OBJECT_MAPPER.readValue(input, ReadFileInput.class);

            if (LOG_ENABLE) {
                log.info("读取文件: {}", readFileInput.getPath());
            }

            Path fullPath = resolvePath(readFileInput.getPath());
            byte[] bytes = Files.readAllBytes(fullPath);
            String content = new String(bytes, java.nio.charset.StandardCharsets.UTF_8);

            if (LOG_ENABLE) {
                log.info("读取文件成功 {} ({} bytes)", readFileInput.getPath(), content.length());
            }

            return content;
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("错误: {}", e.getMessage());
            }
            return "读取文件错误: " + e.getMessage();
        }
    }

    /**
     * 写入内容到指定文件，支持./../相对路径
     *
     * @param input
     * @return
     */
    public static String writeFile(String input) {
        try {
            WriteFileInput writeFileInput = OBJECT_MAPPER.readValue(input, WriteFileInput.class);

            if (LOG_ENABLE) {
                log.info("写入文件: {}", writeFileInput.getPath());
            }

            Path fullPath = resolvePath(writeFileInput.getPath());

            // Ensure parent directories exist
            if (fullPath.getParent() != null) {
                Files.createDirectories(fullPath.getParent());
            }

            Files.write(fullPath, writeFileInput.getContent().getBytes(StandardCharsets.UTF_8));

            if (LOG_ENABLE) {
                log.info("写入文件成功 {} ({} bytes)", writeFileInput.getPath(), writeFileInput.getContent().length());
            }

            return "已写入 " + writeFileInput.getContent().length() + " 字节到 " + writeFileInput.getPath();
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("写入文件错误: {}", e.getMessage());
            }
            return "写入文件错误: " + e.getMessage();
        }
    }

    /**
     * 执行命令并返回结果
     * 该函数接收一个JSON格式的输入字符串，解析出要执行的命令和命令类型，
     * 根据指定的类型（cmd/powershell/bash）使用不同的方式执行命令，
     * 并捕获命令的标准输出和错误输出。
     * <p>
     * 支持的命令类型：
     * - cmd: Windows CMD 命令提示符
     * - powershell: Windows PowerShell
     * - bash: Linux/Mac Bash shell（或 Windows Git Bash）
     * <p>
     * 如果不指定类型，则根据操作系统自动选择：
     * - Windows: 默认使用 cmd
     * - Linux/Mac: 默认使用 bash
     *
     * @param input JSON格式的输入字符串，包含：
     *              - command: 要执行的命令（必填）
     *              - type: 命令类型，可选值为 "cmd"、"powershell"、"bash"（可选）
     * @return 命令执行结果字符串，包含标准输出和错误信息（如果有）；如果执行失败，会包含错误码和错误信息
     */
    /** bash 危险命令黑名单：最后一道底线（与 permission 能力的可配置规则互补，参考 Python s01） */
    private static final String[] DANGEROUS_COMMANDS = {
            "rm -rf /", "sudo", "shutdown", "reboot", "> /dev/",
            // Windows 等价命令（原先只有 Unix 条目，Windows 上黑名单几乎为空）
            "rd /s /q c:", "rmdir /s /q c:", "del /f /s /q c:", "remove-item -recurse c:",
            "format c:", "format d:", "format e:", "diskpart", "reg delete hklm"
    };
    /** 单条命令最大执行时长（秒）：超时强杀子进程，防止交互式命令把 Agent 挂死 */
    private static final long BASH_TIMEOUT_SECONDS = 120;
    /** 单次工具结果最大字符数：超长截断，防止大输出撑爆上下文 */
    private static final int BASH_MAX_OUTPUT_CHARS = 50_000;

    public static String executeBash(String input) {
        try {
            BashInput bashInput = OBJECT_MAPPER.readValue(input, BashInput.class);
            String command = bashInput.getCommand();
            String type = bashInput.getType();

            if (command == null || command.isBlank()) {
                return "错误: command 不能为空";
            }
            // 危险命令黑名单：命中直接拦截，不执行（统一小写比较，避免 Rd /S /Q C: 这类大小写绕过）
            String commandLower = command.toLowerCase();
            for (String dangerous : DANGEROUS_COMMANDS) {
                if (commandLower.contains(dangerous)) {
                    return "Error: Dangerous command blocked";
                }
            }

            if (LOG_ENABLE) {
                log.info("执行指令: {}, 类型: {}", command, type);
            }

            ProcessBuilder processBuilder;
            if (type != null && !type.isEmpty()) {
                switch (type.toLowerCase()) {
                    case "cmd":
                        processBuilder = new ProcessBuilder("cmd.exe", "/c", command);
                        break;
                    case "powershell":
                        processBuilder = new ProcessBuilder("powershell.exe", "-Command", command);
                        break;
                    case "bash":
                        processBuilder = new ProcessBuilder("bash", "-c", command);
                        break;
                    default:
                        return "错误: 不支持的命令类型 '" + type + "'，仅支持 cmd、powershell 或 bash";
                }
            } else {
                // 未指定类型时，根据操作系统自动选择
                if (System.getProperty("os.name").toLowerCase().contains("win")) {
                    processBuilder = new ProcessBuilder("cmd.exe", "/c", command);
                } else {
                    processBuilder = new ProcessBuilder("bash", "-c", command);
                }
            }

            // 合并 stderr 到 stdout：单流顺序读取，避免"先读 stdout 再读 stderr"在子进程
            // 大量写 stderr 时互相等死（管道缓冲区写满即阻塞）
            processBuilder.redirectErrorStream(true);

            // 根据命令类型与操作系统选择编码
            String charsetName = "bash".equalsIgnoreCase(type)
                    || (!System.getProperty("os.name").toLowerCase().contains("win")
                        && (type == null || type.isEmpty()))
                    ? "UTF-8" : "GBK";

            Process process = processBuilder.start();

            // 看门狗：静默挂起的命令（python 无参、交互式 REPL、常驻 server）不写任何输出，
            // 下方排空循环的 read() 会一直阻塞，后面的超时等待根本执行不到。
            // 看门狗到点强制销毁进程，read() 因管道关闭立即返回 EOF，排空循环自然结束。
            java.util.concurrent.atomic.AtomicBoolean timedOut =
                    new java.util.concurrent.atomic.AtomicBoolean(false);
            Thread watchdog = new Thread(() -> {
                try {
                    if (!process.waitFor(BASH_TIMEOUT_SECONDS, java.util.concurrent.TimeUnit.SECONDS)) {
                        timedOut.set(true);
                        process.destroyForcibly();
                    }
                } catch (InterruptedException ignored) {
                    // 进程已提前结束，看门狗无需继续
                }
            });
            watchdog.setDaemon(true);
            watchdog.start();

            // 持续排空管道（读到 EOF），超出上限后只排空不再拼接；进程结束后 read 返回 -1
            StringBuilder output = new StringBuilder();
            boolean truncated = false;
            try (BufferedReader reader = new BufferedReader(
                    new InputStreamReader(process.getInputStream(), charsetName))) {
                char[] buf = new char[4096];
                int n;
                while ((n = reader.read(buf)) != -1) {
                    if (output.length() < BASH_MAX_OUTPUT_CHARS) {
                        output.append(buf, 0, Math.min(n, BASH_MAX_OUTPUT_CHARS - output.length()));
                    } else {
                        truncated = true;
                    }
                }
            }

            // 排空到 EOF 即进程已退出（自然结束或被看门狗销毁），收尾并回收看门狗线程
            process.waitFor();
            watchdog.interrupt();

            if (timedOut.get()) {
                return "Error: Timeout (" + BASH_TIMEOUT_SECONDS + "s)";
            }
            int exitCode = process.exitValue();

            String result = output.toString().strip();
            if (truncated) {
                result += "... (输出超过 " + BASH_MAX_OUTPUT_CHARS + " 字符已截断)";
            }
            if (result.isEmpty()) {
                return "(no output)";
            }
            if (exitCode != 0) {
                if (LOG_ENABLE) {
                    log.error("执行指令失败: {}, 类型: {}, exitCode: {}", command, type, exitCode);
                }
                return "执行指令失败，exitCode: " + exitCode + "\n输出: " + result;
            }

            if (LOG_ENABLE) {
                log.info("执行指令成功: {}, 类型: {}", command, type);
            }
            return result;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return "Error: 执行被中断";
        } catch (Exception e) {
            return "Error: " + e.getMessage();
        }
    }

    /**
     * 编辑文件内容，支持替换或追加操作
     * 功能说明：
     * 1. 解析输入的JSON字符串为EditFileInput对象
     * 2. 验证输入参数有效性（路径非空且新旧字符串不同）
     * 3. 读取目标文件内容，处理文件不存在的情况
     * 4. 执行替换或追加操作：
     * - 当oldStr为空时直接追加newStr
     * - 当oldStr存在且唯一时执行替换
     * - 当oldStr不存在或出现多次时报错
     * 5. 将修改后的内容写回文件
     *
     * @param input JSON格式的输入字符串，包含：
     *              - path: 文件路径（必填）
     *              - oldStr: 要被替换的字符串（可选）
     *              - newStr: 要写入的新字符串（必填）
     * @return 操作结果字符串：
     * - "OK" 表示成功
     * - 错误信息字符串（如参数无效、文件读取错误等）
     */
    public static String editFile(String input) {
        try {
            EditFileInput editFileInput = OBJECT_MAPPER.readValue(input, EditFileInput.class);

            // [修复] 第一步：校验路径
            if (editFileInput.getPath() == null || editFileInput.getPath().isEmpty()) {
                if (LOG_ENABLE) {
                    log.error("编辑文件失败: 路径不能为空");
                }
                return "错误: 路径不能为空";
            }

            // [修复] 第二步：仅在 oldStr 不为 null 时检查是否与 newStr 相同
            if (editFileInput.getOldStr() != null && editFileInput.getOldStr().equals(editFileInput.getNewStr())) {
                if (LOG_ENABLE) {
                    log.error("编辑文件失败: oldStr 和 newStr 不能相同");
                }
                return "错误: oldStr 和 newStr 不能相同";
            }

            if (LOG_ENABLE) {
                log.info("编辑文件: {} (替换 {} 内容 ，新增 {} 内容)",
                        editFileInput.getPath(), editFileInput.getOldStr(), editFileInput.getNewStr());
            }

            Path filePath = resolvePath(editFileInput.getPath());
            String oldContent;

            try {
                oldContent = new String(Files.readAllBytes(filePath), java.nio.charset.StandardCharsets.UTF_8);
            } catch (IOException e) {
                // 文件不存在，或者oldStr为空则创建新文件
                if (editFileInput.getOldStr() == null || editFileInput.getOldStr().isEmpty()) {
                    return createNewFile(filePath, editFileInput.getNewStr());
                }
                if (LOG_ENABLE) {
                    log.error("读取文件错误 {}: {}", editFileInput.getPath(), e.getMessage());
                }
                return "读取文件错误: " + e.getMessage();
            }

            // oldStr为空，直接追加newStr
            String newContent;
            if (editFileInput.getOldStr() == null || editFileInput.getOldStr().isEmpty()) {
                newContent = oldContent + editFileInput.getNewStr();
            } else {
                // oldStr不存在时（往往AI在生成的过程中，用户也可以在修改一些内容），报错
                int count = countOccurrences(oldContent, editFileInput.getOldStr());
                if (count == 0) {
                    if (LOG_ENABLE) {
                        log.error("编辑文件错误，oldStr没有在文件里 {}", editFileInput.getPath());
                    }
                    return "错误: oldStr没有在文件里";
                }
                // oldStr出现多次时，报错
                if (count > 1) {
                    if (LOG_ENABLE) {
                        log.error("编辑文件错误: oldStr出现 {} 次在文件里 {}, 应该只有一次",
                                count, editFileInput.getPath());
                    }
                    return "错误: oldStr出现 " + count + " 次在文件里, 应该只有一次";
                }

                // 检测原文件的换行符类型
                boolean usesWindowsLineEnding = oldContent.contains("\r\n");

                // 归一化处理：统一为 \n 换行符，处理制表符和空格
                String normalizedOldContent = normalizeForReplace(oldContent);
                String normalizedOldStr = normalizeForReplace(editFileInput.getOldStr());
                String normalizedNewStr = normalizeForReplace(editFileInput.getNewStr());

                // 使用归一化后的字符串进行替换
                String normalizedNewContent = normalizedOldContent.replace(normalizedOldStr, normalizedNewStr);

                // 恢复原文件的换行符格式
                newContent = usesWindowsLineEnding
                        ? normalizedNewContent.replace("\n", "\r\n")
                        : normalizedNewContent;
            }

            Files.write(filePath, newContent.getBytes(), StandardOpenOption.WRITE, StandardOpenOption.TRUNCATE_EXISTING);

            if (LOG_ENABLE) {
                log.info("编辑文件成功 {}", editFileInput.getPath());
            }

            return "OK";
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("编辑文件失败: {}", e.getMessage());
            }
            return "编辑文件失败: " + e.getMessage();
        }
    }

    /**
     * 智能路径解析：支持绝对路径和相对路径
     * <p>
     * - 绝对路径：直接使用（当 ROOT="*" 时无限制；否则需在 ROOT 范围内）
     * - 相对路径：从 ROOT 解析
     *
     * @param inputPath 用户输入的路径
     * @return 解析后的完整路径
     * @throws IllegalArgumentException 当路径超出 ROOT 限制时抛出
     */
    private static Path resolvePath(String inputPath) {
        if (inputPath == null || inputPath.isEmpty()) {
            throw new IllegalArgumentException("路径不能为空");
        }

        Path input = Paths.get(inputPath);

        // 绝对路径处理
        if (input.isAbsolute()) {
            // UNRESTRICTED_PATH_MODE=true 表示无限制模式
            if (UNRESTRICTED_PATH_MODE) {
                if (LOG_ENABLE) {
                    log.info("UNRESTRICTED_PATH_MODE=true，允许任意绝对路径: {}", inputPath);
                }
                return input.normalize();
            }

            // 普通模式：检查绝对路径是否在 ROOT 范围内
            Path rootPath = Paths.get(ROOT).toAbsolutePath();
            Path resolved = input.normalize();

            // 检查 resolved 是否以 rootPath 开头（安全沙箱）
            if (!resolved.startsWith(rootPath)) {
                throw new IllegalArgumentException(
                        "路径必须在项目目录内。ROOT=" + ROOT + "，尝试访问: " + inputPath);
            }

            if (LOG_ENABLE) {
                log.info("绝对路径（已验证在 ROOT 范围内）: {} -> {}", inputPath, resolved);
            }
            return resolved;
        }

        // 相对路径：从 ROOT 解析
        Path rootPath = Paths.get(ROOT).toAbsolutePath();
        Path resolved = rootPath.resolve(inputPath).normalize();

        // 再次检查（防止 ../ 跳出，除非在非限制模式）
        if (!UNRESTRICTED_PATH_MODE && !resolved.startsWith(rootPath)) {
            throw new IllegalArgumentException(
                    "相对路径解析后超出项目目录。ROOT=" + ROOT + "，输入: " + inputPath);
        }

        if (LOG_ENABLE) {
            log.info("相对路径解析: {} -> {}", inputPath, resolved);
        }
        return resolved;
    }

    /**
     * 使用glob模式查找匹配的文件和目录
     * 类似Python的glob.glob()，支持通配符匹配文件路径
     *
     * 支持的glob模式：
     * - *: 匹配当前目录下所有文件和目录
     * - *.ext: 匹配当前目录下所有.ext文件
     * - test_*.py: 匹配以test_开头的Python文件
     *
     * @param input JSON格式的输入参数，包含pattern字段（glob匹配模式）
     * @return 匹配的文件路径列表，每行一个路径
     *         如果没有匹配则返回"(no matches)"
     *         如果发生错误则返回错误信息
     */
    public static String glob(String input) {
        try {
            GlobInput globInput = OBJECT_MAPPER.readValue(input, GlobInput.class);

            if (globInput.getPattern() == null || globInput.getPattern().isEmpty()) {
                if (LOG_ENABLE) {
                    log.error("glob pattern不能为空");
                }
                return "错误: pattern不能为空";
            }

            String pattern = globInput.getPattern();
            if (LOG_ENABLE) {
                log.info("执行glob匹配: {}", pattern);
            }

            // 确定搜索的根目录
            final Path startPath = Paths.get(ROOT).toAbsolutePath();

            // 处理glob模式中的路径部分
            final String globPattern;
            Path searchPath = startPath;
            boolean recursive = false;

            // 如果pattern包含路径分隔符，提取路径部分
            int lastSlash = pattern.lastIndexOf('/');
            if (lastSlash >= 0) {
                String pathPart = pattern.substring(0, lastSlash);
                if (!pathPart.isEmpty()) {
                    // 检查是否包含 **，表示递归搜索
                    if (pathPart.contains("**")) {
                        recursive = true;
                        // 对于 **，从根目录开始递归搜索
                        if (pathPart.equals("**")) {
                            searchPath = startPath;
                        } else {
                            // 解析相对路径（如 src/**）
                            searchPath = startPath.resolve(pathPart.replace("**", "")).normalize();
                        }
                        globPattern = pattern.substring(lastSlash + 1);
                    } else if (pathPart.equals("*")) {
                        // * 表示当前目录，特殊处理（如 */ 模式）
                        searchPath = startPath;
                        globPattern = "*";
                    } else {
                        // 普通相对路径
                        searchPath = startPath.resolve(pathPart).normalize();
                        globPattern = pattern.substring(lastSlash + 1);
                    }
                } else {
                    // pattern 以 / 开头，如 */
                    // 特殊处理：*/ 模式表示只匹配当前目录下的所有目录
                    globPattern = "*"; // 设置为匹配所有，由onlyDirectories控制只返回目录
                }
            } else {
                globPattern = pattern;
            }

            // 确保搜索路径在允许的范围内
            if (!UNRESTRICTED_PATH_MODE && !searchPath.startsWith(startPath)) {
                return "错误: 搜索路径超出允许范围";
            }

            StringBuilder results = new StringBuilder();
            int matchCount = 0;

            // 判断是否只返回目录
            boolean onlyDirectories = pattern.endsWith("/");
            // 判断是否匹配所有
            boolean matchAll = pattern.equals("*");

            try (Stream<Path> stream = recursive ? Files.walk(searchPath) : Files.list(searchPath)) {
                List<String> matches = stream
                        .filter(path -> {
                            try {
                                boolean isDirectory = Files.isDirectory(path);
                                boolean isFile = Files.isRegularFile(path);

                                // 如果pattern明确要求目录，只匹配目录
                                if (onlyDirectories) {
                                    return isDirectory;
                                }

                                // 如果pattern是 *，匹配文件和目录
                                if (matchAll) {
                                    return true;
                                }

                                // 其他模式（如 *.py），只匹配文件
                                if (isFile) {
                                    String fileName = path.getFileName().toString();
                                    // 特殊处理：globPattern是单个"*"，匹配所有文件
                                    if (globPattern.equals("*")) {
                                        return true;
                                    }
                                    if (globPattern.startsWith("*.")) {
                                        // 处理 *.ext 模式
                                        return fileName.endsWith(globPattern.substring(1));
                                    } else if (globPattern.length() > 1 && globPattern.startsWith("*") && globPattern.endsWith("*")) {
                                        // 处理 *模式* 模式（确保长度>1避免单个*的情况）
                                        String patternPart = globPattern.substring(1, globPattern.length() - 1);
                                        return fileName.contains(patternPart);
                                    } else if (globPattern.startsWith("*") && globPattern.length() > 1) {
                                        // 处理 *开头模式
                                        String patternPart = globPattern.substring(1);
                                        return fileName.endsWith(patternPart);
                                    } else if (globPattern.endsWith("*")) {
                                        // 处理 *结尾模式
                                        String patternPart = globPattern.substring(0, globPattern.length() - 1);
                                        return fileName.startsWith(patternPart);
                                    } else {
                                        // 精确匹配
                                        return fileName.equals(globPattern);
                                    }
                                }
                                return false;
                            } catch (Exception e) {
                                return false;
                            }
                        })
                        .map(path -> {
                            try {
                                // 返回相对于ROOT的路径
                                Path relativePath = startPath.relativize(path.toAbsolutePath());
                                String result = relativePath.toString().replace("\\", "/");
                                // 如果是目录且pattern不是 */，添加/标识
                                boolean isDirectory = Files.isDirectory(path);
                                if (isDirectory && !onlyDirectories) {
                                    return result + "/";
                                }
                                return result;
                            } catch (IllegalArgumentException e) {
                                // 如果路径无法相对化，返回绝对路径
                                return path.toAbsolutePath().toString().replace("\\", "/");
                            }
                        })
                        .sorted()
                        .toList();

                                int globLimit = 200;
                for (String match : matches) {
                    if (matchCount >= globLimit) {
                        results.append("... (匹配过多已截断，请收窄 pattern)").append("\n");
                        break;
                    }
                    results.append(match).append("\n");
                    matchCount++;
                }
            }

            if (LOG_ENABLE) {
                log.info("glob匹配完成: pattern={}, 找到{}个匹配", pattern, matchCount);
            }

            if (matchCount == 0) {
                return "(no matches)";
            }

            return results.toString().trim();
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("glob执行错误: {}", e.getMessage());
            }
            return "glob执行错误: " + e.getMessage();
        }
    }

    /**
     * 使用ripgrep工具在指定路径下搜索代码内容
     * 支持正则表达式匹配、大小写敏感控制、文件类型过滤等功能。
     *
     * @param input JSON格式的输入参数，包含以下字段：
     *              - pattern: 必填，要搜索的内容（支持正则表达式）
     *              - path: 可选，搜索路径（默认为当前目录）
     *              - fileType: 可选，文件类型过滤
     *              - caseSensitive: 可选，是否区分大小写（默认为false）
     * @return 搜索结果字符串：
     * - 成功时返回匹配的代码行（最多显示前50条）
     * - 失败时返回错误信息
     * - 无匹配时返回"没有找到匹配的内容"
     */
    /**
     * 在指定路径下搜索代码内容。
     * <p>引擎选择：ripgrep（自动定位：内置二进制 → 环境变量 RG_PATH → PATH）优先，
     * 不可用时自动降级为纯 Java 实现，输出格式统一为 {@code 路径:行号:内容}。
     * 支持正则表达式匹配、大小写敏感控制、文件类型过滤。
     *
     * @param input JSON格式的输入参数
     * @return 搜索结果字符串（最多 50 行）；失败时返回错误信息（含 stderr 片段）
     */
    public static String searchContent(String input) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            ContentSearchInput searchInput = mapper.readValue(input, ContentSearchInput.class);

            String pattern = searchInput.getPattern();
            String path = searchInput.getPath() != null ? searchInput.getPath() : ".";
            String fileType = searchInput.getFileType();
            boolean caseSensitive = searchInput.getCaseSensitive() != null ? searchInput.getCaseSensitive() : false;

            if (pattern == null || pattern.isEmpty()) {
                return "错误: pattern不能为空";
            }

            Path rg = RipgrepLocator.locate();
            String result = rg != null
                    ? ripgrepSearch(rg, pattern, path, fileType, caseSensitive)
                    : JavaContentSearcher.search(pattern, path, fileType, caseSensitive);

            String[] lines = result.split("\n");
            if (lines.length > 50 && !result.contains("仅展示前")) {
                result = String.join("\n", Arrays.copyOf(lines, 50)) +
                        String.format("\n... (展示前 50 个匹配的内容 %d)", lines.length);
            }
            return result;
        } catch (Exception e) {
            log.error("搜索内容错误", e);
            return "搜索内容错误: " + e.getMessage();
        }
    }

    /**
     * ripgrep 引擎：进程调用加固版（stderr 独立消费防挂死 / 30 秒超时 / 64KB 边读边截断）。
     */
    private static String ripgrepSearch(Path rg, String pattern, String path, String fileType, boolean caseSensitive) {
        List<String> args = new ArrayList<>();
        args.add(rg.toString());
        args.add("--line-number");
        args.add("--with-filename");
        args.add("--color=never");
        if (!caseSensitive) {
            args.add("--ignore-case");
        }
        if (fileType != null && !fileType.isEmpty()) {
            args.add("--type");
            args.add(fileType);
        }
        args.add(pattern);
        args.add(path);

        StringBuilder stdoutBuf = new StringBuilder();
        StringBuilder stderrBuf = new StringBuilder();
        final int MAX_RESULT_CHARS = 64 * 1024;
        final int MAX_STDERR_CHARS = 2000;

        try {
            ProcessBuilder pb = new ProcessBuilder(args);
            Process process = pb.start();

            Thread errThread = new Thread(() -> {
                try (BufferedReader errReader = new BufferedReader(
                        new InputStreamReader(process.getErrorStream(), StandardCharsets.UTF_8))) {
                    char[] buf = new char[1024];
                    int n;
                    while ((n = errReader.read(buf)) != -1 && stderrBuf.length() < MAX_STDERR_CHARS) {
                        stderrBuf.append(buf, 0, n);
                    }
                } catch (Exception ignored) {
                }
            }, "rg-stderr-reader");
            errThread.setDaemon(true);
            errThread.start();

            boolean truncated = false;
            try (BufferedReader reader = new BufferedReader(
                    new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
                char[] buf = new char[4096];
                int n;
                while ((n = reader.read(buf)) != -1) {
                    stdoutBuf.append(buf, 0, n);
                    if (stdoutBuf.length() >= MAX_RESULT_CHARS) {
                        truncated = true;
                        break;
                    }
                }
            }

            if (truncated) {
                process.destroyForcibly();
                process.waitFor(5, java.util.concurrent.TimeUnit.SECONDS);
                return stdoutBuf.toString().trim() + "\n... (结果过大已截断)";
            }

            if (!process.waitFor(30, java.util.concurrent.TimeUnit.SECONDS)) {
                process.destroyForcibly();
                return "错误: 搜索超时（30秒），请尝试缩小搜索路径范围或收紧匹配条件";
            }

            errThread.join(1000);
            int exitCode = process.exitValue();
            if (exitCode == 1) {
                return "没有找到匹配的内容";
            }
            if (exitCode != 0) {
                String stderrSnippet = stderrBuf.length() > 500 ? stderrBuf.substring(0, 500) : stderrBuf.toString();
                return "错误: 搜索失败 (exit code=" + exitCode + ") " + stderrSnippet.trim();
            }
            return stdoutBuf.toString().trim();
        } catch (Exception e) {
            // rg 异常时兜底走纯 Java 实现，保证工具可用
            return JavaContentSearcher.search(pattern, path, fileType, caseSensitive);
        }
    }




    /**
     * 创建新文件并写入内容，如果父目录不存在则自动创建
     *
     * @param filePath 要创建的文件路径
     * @param content 要写入文件的内容
     * @return 返回操作结果字符串，包含成功创建的文件路径
     * @throws IOException 当文件创建或写入过程中发生I/O错误时抛出
     */
    private static String createNewFile(Path filePath, String content) throws IOException {
        if (AIConstants.LOG_ENABLE) {
            log.info("创建文件: {} ({} bytes)", filePath, content.length());
        }

        Path parent = filePath.getParent();
        if (parent != null && !Files.exists(parent)) {
            if (AIConstants.LOG_ENABLE) {
                log.info("创建文件夹: {}", parent);
            }
            Files.createDirectories(parent);
        }

        Files.write(filePath, content.getBytes(), StandardOpenOption.CREATE);

        if (AIConstants.LOG_ENABLE) {
            log.info("成功创建文件 {}", filePath);
        }

        return "成功创建文件 " + filePath;
    }

    // ============================== openclaw 特有：目录列表 ==============================

    /**
     * 列出指定目录下的所有文件和子目录（递归遍历）
     * 可跳过指定前缀的目录
     *
     * @param input JSON格式的输入参数，包含要遍历的目录路径（path字段）
     *                如果path为空或null，则默认使用当前目录(".")
     * @return JSON格式的字符串，包含所有找到的文件和目录的相对路径列表
     *         如果发生错误，返回错误信息字符串
     */
    public static String listFiles(String input) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            ListFilesInput listFilesInput = mapper.readValue(input, ListFilesInput.class);

            String dir = ROOT;
            String fileType;
            if (listFilesInput.getPath() != null && !listFilesInput.getPath().isEmpty()) {
                dir = ROOT + File.separator + listFilesInput.getPath();
            }
            if (listFilesInput.getFileType() != null) {
                fileType = listFilesInput.getFileType();
            } else {
                fileType = null;
            }
            if (AIConstants.LOG_ENABLE) {
                log.info("列出文件: {}", dir);
            }

            ArrayNode arrayNode = OBJECT_MAPPER.createArrayNode();
            Path startPath = Paths.get(dir).toAbsolutePath();

            // 定义要排除的目录和文件
            Set<String> excludedDirs = Set.of(".idea", ".git", "target", "node_modules",
                    "build", "dist", "out", "bin", "tmp", "temp", "cache", "logs", "zq_ai_ignores", "hoppinzq-html");

            Set<String> excludedFilePatterns = Set.of(
                    "*.iml", "**/*.iml",
                    "**/test/**"
            );

            FileExclusionHelper exclusionHelper = new FileExclusionHelper(excludedDirs, excludedFilePatterns);

            try (Stream<Path> stream = Files.walk(startPath)) {
                stream.forEach(path -> {
                    try {
                        Path relativePath = startPath.relativize(path);
                        Path absolutePath = relativePath.toAbsolutePath();
                        String relativePathStr = relativePath.toString();
                        String absolutePathStr = absolutePath.toString();
                        String fileOrDirName = relativePath.getFileName().toString();
                        ObjectNode objectNode = OBJECT_MAPPER.createObjectNode();
                        objectNode.put("path", relativePathStr);
                        objectNode.put("absolutePath", absolutePathStr);

                        // 使用排除助手检查
                        boolean shouldExclude = exclusionHelper.shouldExclude(relativePathStr, Files.isDirectory(path));

                        if (shouldExclude) {
                            return;
                        }

                        if (!relativePathStr.isEmpty()) {
                            if (Files.isDirectory(path)) {
                                if (fileType == null || fileType.isEmpty()) {
                                    objectNode.put("type", "directory");
                                    objectNode.put("dirName", fileOrDirName);
                                    arrayNode.add(objectNode);
                                }
                            } else {
                                String ext = "";
                                int dotIndex = relativePathStr.lastIndexOf(".");
                                if (dotIndex > 0) {
                                    ext = relativePathStr.substring(dotIndex + 1);
                                } else if (dotIndex == 0) {
                                    ext = relativePathStr.substring(1);
                                }
                                
                                if (fileType == null || fileType.isEmpty() || fileType.equalsIgnoreCase(ext)) {
                                    objectNode.put("type", "file");
                                    objectNode.put("fileName", fileOrDirName);
                                    arrayNode.add(objectNode);
                                }
                            }
                        }
                    } catch (Exception e) {
                        if (log.isErrorEnabled()) {
                            log.error("错误的路径: {}", e.getMessage());
                        }
                    }
                });
            }

            String result = OBJECT_MAPPER.writeValueAsString(arrayNode);

            if (AIConstants.LOG_ENABLE) {
                log.info("找到{}个文件，目录 {}", arrayNode.size(), dir);
            }

            return result;
        } catch (Exception e) {
            if (AIConstants.LOG_ENABLE) {
                log.error("列出文件错误: {}", e.getMessage());
            }
            return "列出文件错误: " + e.getMessage();
        }
    }


    /**
     * 使用ripgrep工具在指定路径下搜索代码内容
     * 支持正则表达式匹配、大小写敏感控制、文件类型过滤等功能。
     *
     * @param input JSON格式的输入参数，包含以下字段：
     *              - pattern: 必填，要搜索的内容（支持正则表达式）
     *              - path: 可选，搜索路径（默认为当前目录）
     *              - fileType: 可选，文件类型过滤
     *              - caseSensitive: 可选，是否区分大小写（默认为false）
     * @return 搜索结果字符串：
     *         - 成功时返回匹配的代码行（最多显示前50条）
     *         - 失败时返回错误信息
     *         - 无匹配时返回"没有找到匹配的内容"
     */

    // ============================== openclaw 特有：能力型工具（manager 经注入获取） ==============================

    public static String executeSubAgent(String input) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            SubAgentInput subAgentInput = mapper.readValue(input, SubAgentInput.class);
            return SubAgent.executeSubAgent(subAgentInput);
        } catch (Exception e) {
            if (AIConstants.LOG_ENABLE) {
                log.error("调用子代理错误: {}", e.getMessage());
            }
            return "调用子代理错误: " + e.getMessage();
        }
    }

    public static String skillLoad(String inputJson) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            LoadSkillInput input = mapper.readValue(inputJson, LoadSkillInput.class);
            String skillName = input.getSkillName();

            String skillContent = new SkillLoader().getSkill(skillName);
            if (skillContent.startsWith("Error:")) {
                return skillContent;
            }

            return skillContent;
        } catch (Exception e) {
            return "加载Skills错误: " + e.getMessage();
        }
    }

    /**
     * 手动压缩工具 - 触发Layer 3压缩
     *
     * 功能说明：
     * - 设置手动压缩请求标志，由主循环检测并执行压缩
     * - focus参数可选，用于指定压缩重点（如保留特定类型的消息）
     * - 未指定focus时默认为"general"（通用压缩）
     *
     * 执行时机：用户主动调用compact工具时
     *
     * @param input 压缩参数（包含可选的focus字段）
     * @return 压缩请求确认消息
     */
    public static String compact(CompactInput input) {
        // 设置手动压缩请求标志，主循环会检测此标志并执行压缩
        manualCompactRequested = true;
        // 返回确认消息，显示压缩重点（如果未指定则显示"通用"）
        return "手动压缩已请求。压缩重点: " + (input.getFocus() != null ? input.getFocus() : "通用");
    }

    // ==================== 后台任务工具方法 ====================

    /**
     * 在后台线程中执行命令
     * <p>
     * 功能说明：
     * - 解析输入的JSON字符串为BackgroundRunInput对象
     * - 立即返回task_id，不阻塞主线程
     * - 适用于耗时命令如 npm install、pytest、docker build等
     *
     * @param input JSON格式的输入参数，包含：command（要在后台执行的bash命令）
     * @return 后台任务启动确认消息，包含task_id
     */
    public static String backgroundRun(String input) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            BackgroundRunInput runInput = mapper.readValue(input, BackgroundRunInput.class);

            if (LOG_ENABLE) {
                log.info("启动后台任务: {}", runInput.getCommand());
            }

            return getBackgroundManager().runInBackground(runInput.getCommand());
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("启动后台任务失败: {}", e.getMessage());
            }
            return "启动后台任务失败: " + e.getMessage();
        }
    }

    /**
     * 检查后台任务状态
     * <p>
     * 功能说明：
     * - 解析输入的JSON字符串为CheckBackgroundInput对象
     * - 如果提供了taskId，检查指定任务的状态
     * - 如果未提供taskId，列出所有后台任务
     *
     * @param input JSON格式的输入参数，包含：taskId（要检查的任务ID，可选）
     * @return 任务状态信息或所有任务列表
     */
    public static String checkBackground(String input) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            CheckBackgroundInput checkInput = mapper.readValue(input, CheckBackgroundInput.class);

            String taskId = checkInput.getTaskId();
            if (taskId != null && !taskId.isEmpty()) {
                if (LOG_ENABLE) {
                    log.info("检查后台任务状态: {}", taskId);
                }
                return getBackgroundManager().checkStatus(taskId);
            } else {
                if (LOG_ENABLE) {
                    log.info("列出所有后台任务");
                }
                return getBackgroundManager().listAllTasks();
            }
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("检查后台任务失败: {}", e.getMessage());
            }
            return "检查后台任务失败: " + e.getMessage();
        }
    }

    // ==================== 任务管理工具方法 ====================

    /**
     * 创建新任务
     * <p>
     * 功能说明：
     * - 解析输入的JSON字符串为TaskCreateInput对象
     * - 调用TaskManager创建新任务
     * - 任务会被持久化到磁盘（.tasks目录）
     * - 新任务默认状态为pending（待处理）
     *
     * @param input JSON格式的输入参数，包含：
     *              - subject: 任务的标题或简短描述（必填）
     *              - description: 任务的详细说明（可选）
     * @return 创建的任务JSON字符串，包含任务ID、标题、描述和状态
     */
    public static String createTask(String input) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            TaskCreateInput taskInput = mapper.readValue(input, TaskCreateInput.class);

            if (taskInput.getSubject() == null || taskInput.getSubject().isEmpty()) {
                if (LOG_ENABLE) {
                    log.error("创建任务失败: subject不能为空");
                }
                return "错误: 任务标题(subject)不能为空";
            }

            if (LOG_ENABLE) {
                log.info("创建任务: {} - {}", taskInput.getSubject(),
                        taskInput.getDescription() != null ? taskInput.getDescription() : "无描述");
            }

            return getTaskManager().createTask(taskInput.getSubject(), taskInput.getDescription());
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("创建任务失败: {}", e.getMessage());
            }
            return "创建任务失败: " + e.getMessage();
        }
    }

    /**
     * 更新任务
     * <p>
     * 功能说明：
     * - 解析输入的JSON字符串为TaskUpdateInput对象
     * - 支持更新任务状态（pending、in_progress、completed）
     * - 支持添加任务依赖关系（addBlockedBy和addBlocks）
     * - 当任务状态更新为completed时，自动清除依赖关系
     * - 双向更新依赖关系，确保数据一致性
     *
     * @param input JSON格式的输入参数，包含：
     *              - taskId: 要更新的任务ID（必填）
     *              - status: 新的状态（可选）：pending/in_progress/completed
     *              - addBlockedBy: 要添加的前置依赖任务ID列表（可选）
     *              - addBlocks: 要添加的后置任务ID列表（可选）
     * @return 更新后的任务JSON字符串，或错误信息
     */
    public static String updateTask(String input) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            TaskUpdateInput taskInput = mapper.readValue(input, TaskUpdateInput.class);

            if (taskInput.getTaskId() == null) {
                if (LOG_ENABLE) {
                    log.error("更新任务失败: taskId不能为空");
                }
                return "错误: 任务ID(taskId)不能为空";
            }

            if (LOG_ENABLE) {
                log.info("更新任务 #{}: status={}, addBlockedBy={}, addBlocks={}",
                        taskInput.getTaskId(), taskInput.getStatus(),
                        taskInput.getAddBlockedBy(), taskInput.getAddBlocks());
            }

            return getTaskManager().updateTask(
                    taskInput.getTaskId(),
                    taskInput.getStatus(),
                    taskInput.getAddBlockedBy(),
                    taskInput.getAddBlocks()
            );
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("更新任务失败: {}", e.getMessage());
            }
            return "更新任务失败: " + e.getMessage();
        }
    }

    /**
     * 列出所有任务
     * <p>
     * 功能说明：
     * - 从.tasks目录读取所有持久化的任务
     * - 按任务ID排序输出
     * - 显示任务的状态和依赖关系
     * - 便于查看整体进度和确定可执行的任务
     *
     * @param input 输入参数（忽略，为空对象）
     * @return 格式化的任务列表字符串，包含ID、标题、状态和依赖关系；若无任务则返回提示信息
     */
    public static String listTasks(String input) {
        try {
            if (LOG_ENABLE) {
                log.info("列出所有任务");
            }
            return getTaskManager().listAllTasks();
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("列出任务失败: {}", e.getMessage());
            }
            return "列出任务失败: " + e.getMessage();
        }
    }

    /**
     * 获取任务详情
     * <p>
     * 功能说明：
     * - 根据任务ID从.tasks目录读取任务完整信息
     * - 返回任务的详细JSON数据
     * - 包含任务的所有属性：ID、标题、描述、状态、依赖关系等
     *
     * @param input JSON格式的输入参数，包含：taskId（要查询的任务ID）
     * @return 任务的完整JSON字符串，包含所有详细信息；若任务不存在则返回错误信息
     */
    public static String getTask(String input) {
        try {
            ObjectMapper mapper = new ObjectMapper();
            TaskGetInput taskInput = mapper.readValue(input, TaskGetInput.class);

            if (LOG_ENABLE) {
                log.info("获取任务详情: #{}", taskInput.getTaskId());
            }
            return getTaskManager().getTask(taskInput.getTaskId());
        } catch (Exception e) {
            if (LOG_ENABLE) {
                log.error("获取任务详情失败: {}", e.getMessage());
            }
            return "获取任务详情失败: " + e.getMessage();
        }
    }

    /**
     * 统计子字符串在主字符串中出现的次数
     * <p>
     * 特性：对空白字符进行归一化处理，将 \r\n 统一为 \n，将制表符转换为空格，
     * 并将每行内连续多个空格压缩为单个空格，这样可以匹配由于缩进格式不同（制表符vs空格）
     * 或换行符不同（\r\n vs \n）导致的视觉上相同但技术上不同的字符串。
     *
     * @param str    主字符串，如果为null则返回0
     * @param substr 要查找的子字符串，如果为null或空字符串则返回0
     * @return 子字符串在主字符串中出现的次数
     */
    private static int countOccurrences(String str, String substr) {
        if (str == null || substr == null || substr.isEmpty()) {
            return 0;
        }

        String normalizedStr = normalizeForReplace(str);
        String normalizedSubstr = normalizeForReplace(substr);

        int count = 0;
        int idx = 0;
        while ((idx = normalizedStr.indexOf(normalizedSubstr, idx)) != -1) {
            count++;
            idx += normalizedSubstr.length();
        }
        return count;
    }

    /**
     * 归一化字符串用于替换操作
     * <p>
     * 将 \r\n 统一为 \n，将制表符转换为4个空格（保持代码缩进结构）。
     * 这样可以匹配由于缩进格式不同（制表符vs空格）或换行符不同（\r\n vs \n）导致的视觉上相同但技术上不同的字符串。
     *
     * @param str 要归一化的字符串
     * @return 归一化后的字符串
     */
    private static String normalizeForReplace(String str) {
        if (str == null) {
            return null;
        }

        // 统一换行符：将 \r\n 和 \r 都转换为 \n
        String normalized = str.replace("\r\n", "\n").replace("\r", "\n");

        // 将制表符转换为4个空格（保持代码缩进结构）
        normalized = normalized.replace("\t", "    ");

        return normalized;
    }

}
