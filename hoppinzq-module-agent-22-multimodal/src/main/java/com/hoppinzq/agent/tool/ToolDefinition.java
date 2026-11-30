package com.hoppinzq.agent.tool;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.hoppinzq.agent.tool.schema.BashInput;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

import static com.hoppinzq.agent.constant.AIConstants.OBJECT_MAPPER;
import com.hoppinzq.agent.tool.schema.GlobInput;

/**
 * s22 工具定义。
 * <p>本模块只保留基座工具 bash；多模态工具（read_file 图片增强 / screenshot）
 * 属于特性侵入，已随能力化移入 {@code capability/multimodal/MultimodalCapability#tools()}。
 *
 * @author hoppinzq
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ToolDefinition {

    /**
     * Bash 命令执行工具定义
     * <p>
     * 执行 Shell 命令并返回输出结果。支持多种命令类型，适用于文件操作、程序执行、系统信息查询等场景。
     * </p>
     */
    public static ToolDefinition BashDefinition = new ToolDefinition(
            "bash",
            "执行 Shell 命令并返回其输出结果。适用于需要运行各种 Shell 命令的场景，可用于文件操作、程序执行、系统信息查询等多种任务。比如：如果用户让你打开网站，直接使用 start [url]；你要进入目录，如果返回系统找不到指定的路径，则尝试一下绝对路径。始终记住，你处于 " + System.getProperty("os.name").toLowerCase() + " 操作系统。"
                    + "列目录或按模式查找文件，优先使用 glob 工具（输出干净、可直接过滤）；确需用命令时，Windows 用 dir /b、Unix 用 ls -1，"
                    + "避免卷标、目录统计头部等噪声占用上下文。",
            createInputSchema(
                    Map.of(
                            "command", createProperty("string", "要执行的命令字符串。"),
                            "type", createProperty("string", "命令类型，可选值：cmd（Windows CMD）、powershell（Windows PowerShell）、bash（Linux/Mac）。如不指定，系统将根据操作系统自动选择。")
                    ),
                    List.of("command")
            ),
            BashInput.class,
            Tools::executeBash
    );

public static ToolDefinition GlobDefinition = new ToolDefinition(
            "glob",
            "使用glob模式查找匹配的文件和目录。\n\n支持通配符匹配文件路径，类似Python的glob.glob()功能。\n支持的glob模式：\n- *: 匹配当前目录下所有文件和目录\n- *.ext: 匹配当前目录下所有.ext文件\n- **/*.ext: 递归匹配所有.ext文件\n- test_*.py: 匹配以test_开头的Python文件\n- */: 只匹配目录\n\n列目录或按模式查找文件时优先使用本工具（而不是 bash 的 dir / ls），输出更干净、可直接过滤。",
            createInputSchema(
                    Map.of(
                            "pattern", createProperty("string", "Glob匹配模式，支持通配符。例如：*.java, **/*.json, test_*.py")
                    ),
                    List.of("pattern")
            ),
            GlobInput.class,
            Tools::glob
    );

    // toolCall 或者 MCP需要用的三个字段
    private String name;
    private String description;
    /** 协议中立的 JSON Schema（type/properties/required），由 Provider 转为各自 SDK 类型 */
    private ObjectNode inputSchema;

    // 工具的参数类型和处理函数
    private Class<?> type;
    private Function<String, String> function;
    private TypedToolInvoker typedInvoker;

    @FunctionalInterface
    public interface TypedToolFunction<T> {
        String apply(T input) throws Exception;
    }

    @FunctionalInterface
    public interface TypedToolInvoker {
        String apply(Object input) throws Exception;
    }

    public ToolDefinition(String name, String description, ObjectNode inputSchema, Class<?> type, Function<String, String> function) {
        this.name = name;
        this.description = description;
        this.inputSchema = inputSchema;
        this.type = type;
        this.function = function;
        this.typedInvoker = null;
    }

    public <T> ToolDefinition(String name, String description, ObjectNode inputSchema, Class<T> type, TypedToolFunction<T> typedFunction) {
        this.name = name;
        this.description = description;
        this.inputSchema = inputSchema;
        this.type = type;
        this.function = null;
        this.typedInvoker = input -> typedFunction.apply(type.cast(input));
    }

    public String invoke(Object convertedInput) throws Exception {
        if (typedInvoker != null) {
            return typedInvoker.apply(convertedInput);
        }
        if (function != null) {
            if (convertedInput instanceof String) {
                return function.apply((String) convertedInput);
            }
            return function.apply(OBJECT_MAPPER.writeValueAsString(convertedInput));
        }
        throw new IllegalStateException("没有该工具的处理方法: " + name);
    }

    /**
     * 创建属性定义
     */
    public static Map<String, Object> createProperty(String type, String description) {
        Map<String, Object> property = new HashMap<>();
        property.put("type", type);
        property.put("description", description);
        return property;
    }

    /**
     * 创建协议中立的 InputSchema（JSON Schema：type/properties/required），
     * 由 Provider 实现类负责转为各自 SDK 的 schema 类型。
     */
    public static ObjectNode createInputSchema(Map<String, Object> properties, List<String> required) {
        ObjectNode schema = OBJECT_MAPPER.createObjectNode();
        schema.put("type", "object");
        schema.set("properties", OBJECT_MAPPER.valueToTree(properties));
        if (required != null && !required.isEmpty()) {
            schema.set("required", OBJECT_MAPPER.valueToTree(required));
        }
        return schema;
    }
}
