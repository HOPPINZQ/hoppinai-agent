package com.hoppinzq.agent;

import com.hoppinzq.agent.base.ZQAgent;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.tool.ToolDefinition;
import com.hoppinzq.agent.tool.manager.TodoManager;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

import static org.junit.jupiter.api.Assertions.*;

/**
 * 内核冒烟测试：用 {@link FakeLlmProvider} 真正跑一遍工具循环（ZQAgent.runTask）。
 * <p>回归背景：曾经出现过「typed 工具必 NPE」的 P0 缺陷——三道静态门禁（编译 / 字节一致 /
 * Prompt 测试）都通过，但没有任何测试真正执行过一次工具循环。本测试补上这一环：
 * <ul>
 *   <li>同时触发两种工具注册方式：typed（TypedToolInvoker，能力包风格）与
 *       Function（基座工具风格）——typed 路径是 P0 回归点；</li>
 *   <li>断言工具结果以 role=tool 消息回灌到下一次 LLM 请求；</li>
 *   <li>断言没有工具调用时循环正常退出（不死循环、不超迭代上限）。</li>
 * </ul>
 *
 * @author hoppinzq
 */
public class KernelSmokeTest {

    /*
     * setup（类初始化顺序陷阱）：下方静态字段 TYPED_TOOL 调用 ToolDefinition.createInputSchema，
     * 会触发 ToolDefinition 的 <clinit>——其中 TodoDefinition 用了
     * `AgentPermission.todoManager::updateTodos`，接收者为 null 时类初始化直接 NPE。
     * 本静态块必须位于所有静态字段声明之前：先给入口类字段赋值，再让 ToolDefinition 初始化。
     */
    static {
        AgentPermission.todoManager = new TodoManager();
    }

    /** typed 工具的入参（Jackson 反序列化目标：public 无参构造 + public 字段） */
    public static class EchoInput {
        public String text;
    }

    /** typed 工具的执行记录 */
    public static final List<String> TYPED_CALLS = new ArrayList<>();
    /** Function 工具的执行记录 */
    public static final List<String> FN_CALLS = new ArrayList<>();

    /** typed 工具（能力包风格：type != null，走 typedInvoker） */
    public static final ToolDefinition TYPED_TOOL = new ToolDefinition(
            "smoke_typed",
            "typed 工具冒烟测试",
            ToolDefinition.createInputSchema(
                    Map.of("text", ToolDefinition.createProperty("string", "任意文本")),
                    List.of("text")),
            EchoInput.class,
            (EchoInput in) -> {
                TYPED_CALLS.add(in.text);
                return "typed:" + in.text;
            }
    );

    /** Function 工具（基座风格：type == null，走 function） */
    public static final ToolDefinition FN_TOOL = new ToolDefinition(
            "smoke_fn",
            "Function 工具冒烟测试",
            ToolDefinition.createInputSchema(
                    Map.of("text", ToolDefinition.createProperty("string", "任意文本")),
                    List.of("text")),
            null,
            (Function<String, String>) json -> {
                FN_CALLS.add(json);
                return "fn-ok";
            }
    );

    @BeforeEach
    public void resetCalls() {
        TYPED_CALLS.clear();
        FN_CALLS.clear();
    }

    @Test
    public void testRunTaskExecutesBothToolStylesAndFeedsResultsBack() {
        FakeLlmProvider provider = new FakeLlmProvider(
                FakeLlmProvider.toolUse(
                        new LlmMessage.ToolCall("call-1", "smoke_typed", "{\"text\":\"hello\"}"),
                        new LlmMessage.ToolCall("call-2", "smoke_fn", "{\"text\":\"world\"}")),
                FakeLlmProvider.assistantText("任务完成"));

        ZQAgent agent = new ZQAgent(provider, "fake-model", List.of(TYPED_TOOL, FN_TOOL));
        String result = agent.runTask("做个冒烟测试");

        // 1. 两种工具都被执行（typed 路径是 P0 回归点：曾经 typedInvoker == null 分支必 NPE）
        assertEquals(List.of("hello"), TYPED_CALLS, "typed 工具应被执行");
        assertEquals(1, FN_CALLS.size(), "Function 工具应被执行");

        // 2. 共两次 LLM 请求；第二次请求的最后一条消息是 role=tool，内容等于工具返回值
        assertEquals(2, provider.requests.size(), "应有两次 LLM 请求");
        LlmRequest second = provider.requests.get(1);
        List<LlmMessage> msgs = second.getMessages();
        LlmMessage last = msgs.get(msgs.size() - 1);
        assertTrue(last.isTool(), "第二次请求最后一条消息应为 role=tool");
        assertEquals("call-2", last.getToolCallId());
        assertEquals("fn-ok", last.getText(), "tool 消息内容应等于工具返回值");
        assertEquals("user", msgs.get(0).getRole(), "第一次消息应是用户输入");
        assertEquals("assistant", msgs.get(1).getRole(), "第二条应是 assistant 工具调用消息");
        // typed 工具的结果也在回灌列表里
        assertTrue(msgs.stream().anyMatch(m -> m.isTool() && "typed:hello".equals(m.getText())),
                "typed 工具结果应以 role=tool 回灌");

        // 3. runTask 返回第二轮（纯文本）的文本
        assertEquals("任务完成", result);
    }

    @Test
    public void testRunTaskPlainTextExitsImmediately() {
        FakeLlmProvider provider = new FakeLlmProvider(FakeLlmProvider.assistantText("直接回答"));

        ZQAgent agent = new ZQAgent(provider, "fake-model", List.of());
        String result = agent.runTask("问个问题");

        // 没有工具调用：一轮即退出，返回文本（不死循环、不触发迭代上限）
        assertEquals("直接回答", result);
        assertEquals(1, provider.requests.size(), "仅一次 LLM 请求");
        assertEquals("user", provider.requests.get(0).getMessages().get(0).getRole());
    }
}
