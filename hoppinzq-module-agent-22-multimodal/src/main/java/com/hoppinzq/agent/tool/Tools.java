package com.hoppinzq.agent.tool;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hoppinzq.agent.tool.schema.BashInput;
import lombok.extern.slf4j.Slf4j;

import java.io.BufferedReader;
import java.io.InputStreamReader;

import static com.hoppinzq.agent.constant.AIConstants.LOG_ENABLE;
import static com.hoppinzq.agent.constant.AIConstants.OBJECT_MAPPER;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.stream.Stream;
import com.hoppinzq.agent.tool.schema.GlobInput;
import static com.hoppinzq.agent.constant.AIConstants.*;

/**
 * s22 工具集合。
 * <p>多模态工具（read_file 图片增强 / screenshot）已随能力化迁入
 * {@code capability/multimodal/MultimodalCapability}，本类只保留基座工具 bash。
 *
 * @author hoppinzq
 */
@Slf4j
public class Tools {

    /**
     * 执行 Shell 命令。与 s01 实现一致。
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
}
