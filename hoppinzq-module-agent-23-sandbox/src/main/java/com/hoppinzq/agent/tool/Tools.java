package com.hoppinzq.agent.tool;

import com.hoppinzq.agent.tool.schema.GlobInput;
import lombok.extern.slf4j.Slf4j;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.stream.Stream;

import static com.hoppinzq.agent.constant.AIConstants.LOG_ENABLE;
import static com.hoppinzq.agent.constant.AIConstants.OBJECT_MAPPER;
import static com.hoppinzq.agent.constant.AIConstants.ROOT;
import static com.hoppinzq.agent.constant.AIConstants.UNRESTRICTED_PATH_MODE;

/**
 * 工具实现（本模块只有 glob：列目录/按模式查找文件，输出相对路径，可直接过滤）。
 *
 * @author hoppinzq
 */
@Slf4j
public class Tools {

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
