package com.hoppinzq.agent;

import com.hoppinzq.agent.base.WebZQAgent;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.tool.ToolDefinition;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

import static org.junit.jupiter.api.Assertions.*;

/**
 * openclaw WebZQAgent 冒烟测试。
 *
 * <p>openclaw 的 {@code REACT_ENABLE=true}，runTask 走 ReAct 文本协议循环
 * （<thought>/<action>/<action_input> 正则解析），因此本测试用 ReAct 风格的假响应脚本驱动。
 * 工具执行经 WebZQAgent.invokeTool（与内核 invokeTool 同一实现：
 * typed 路径是 P0 回归点，Function 路径回灌 JSON 字符串）。
 *
 * <p>工具执行后的 Observation 以 user 消息回灌下一次请求（ReAct 协议语义，
 * 与案例模块的 role=tool 回灌不同——后者由 01-25 的 KernelSmokeTest 覆盖）。
 *
 * @author hoppinzq
 */
public class WebZQAgentSmokeTest {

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

    /** Function 工具（基座风格：type == null，走 function，入参为 {"input":...,"tool_name":...} JSON 字符串） */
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

    /** ReAct 一轮响应：<thought> + <action> + <action_input> */
    private static com.hoppinzq.agent.client.LlmResponse reactTurn(String action, String actionInputJson) {
        String text = "<thought>需要调用工具</thought>\n"
                + "<action>" + action + "</action>\n"
                + "<action_input>" + actionInputJson + "</action_input>";
        return com.hoppinzq.agent.client.LlmResponse.builder()
                .message(LlmMessage.assistant(text, null))
                .finishReason(com.hoppinzq.agent.client.LlmResponse.FinishReason.STOP)
                .build();
    }

    /** ReAct 收尾响应：纯文本（无 Action → 循环返回该文本） */
    private static com.hoppinzq.agent.client.LlmResponse reactFinal(String text) {
        return com.hoppinzq.agent.client.LlmResponse.builder()
                .message(LlmMessage.assistant("<thought>任务完成</thought>\n" + text, null))
                .finishReason(com.hoppinzq.agent.client.LlmResponse.FinishReason.STOP)
                .build();
    }

    @Test
    public void testReactLoopExecutesBothToolStylesAndFeedsObservationBack() {
        FakeLlmProvider provider = new FakeLlmProvider(
                reactTurn("smoke_typed", "{\"text\":\"hello\"}"),
                reactTurn("smoke_fn", "{\"text\":\"world\"}"),
                reactFinal("全部完成"));

        WebZQAgent agent = new WebZQAgent(provider, "fake-model", List.of(TYPED_TOOL, FN_TOOL));
        String result = agent.runTask("做个冒烟测试");

        // 1. 两种工具都被执行（typed 路径是 P0 回归点）
        assertEquals(List.of("hello"), TYPED_CALLS, "typed 工具应被执行");
        assertEquals(1, FN_CALLS.size(), "Function 工具应被执行");
        assertTrue(FN_CALLS.get(0).startsWith("{\"input\""), "Function 工具应收到 JSON 字符串入参");
        assertTrue(FN_CALLS.get(0).contains("\"tool_name\":\"smoke_fn\""), "入参 JSON 应含 tool_name");

        // 2. 共三次请求；第二次请求的最后一条消息是 Observation 回灌（user 角色，ReAct 语义）
        assertEquals(3, provider.requests.size(), "应有三次 LLM 请求");
        LlmRequest second = provider.requests.get(1);
        List<LlmMessage> msgs = second.getMessages();
        LlmMessage last = msgs.get(msgs.size() - 1);
        assertTrue(last.isUser(), "ReAct 的 Observation 以 user 消息回灌");
        assertTrue(last.getText().contains("Observation:"), "回灌消息应含 Observation 前缀");
        assertTrue(last.getText().contains("typed:hello"), "Observation 应含 typed 工具返回值");

        // 3. 无 Action 的纯文本轮终止循环，runTask 返回该文本
        assertEquals("<thought>任务完成</thought>\n全部完成", result);
    }

    @Test
    public void testRunTaskPlainTextExitsImmediately() {
        FakeLlmProvider provider = new FakeLlmProvider(reactFinal("直接回答"));

        WebZQAgent agent = new WebZQAgent(provider, "fake-model", List.of());
        String result = agent.runTask("问个问题");

        // 无 Action：一轮即退出（不死循环、不触发迭代上限）
        assertEquals("<thought>任务完成</thought>\n直接回答", result);
        assertEquals(1, provider.requests.size(), "仅一次 LLM 请求");
    }

    @Test
    public void testUnknownActionFailsSafe() {
        FakeLlmProvider provider = new FakeLlmProvider(
                reactTurn("no_such_tool", "{}"),
                reactFinal("结束"));

        WebZQAgent agent = new WebZQAgent(provider, "fake-model", List.of(FN_TOOL));
        String result = agent.runTask("问个问题");

        // 未知工具以 Observation 回灌而不是崩溃
        assertEquals(2, provider.requests.size());
        assertTrue(provider.requests.get(1).getMessages().get(
                provider.requests.get(1).getMessages().size() - 1).getText().contains("未知的工具"));
        assertEquals("<thought>任务完成</thought>\n结束", result);
    }
}
