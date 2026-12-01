package com.hoppinzq.wyymusic.service;

import okhttp3.Interceptor;
import okhttp3.Request;
import okhttp3.Response;

import java.io.IOException;
import java.util.Objects;

public class AuthenticationInterceptor implements Interceptor {

    /** cookie 可变：页面扫码登录拿到新 cookie 后原地更新，所有在途/后续请求立即生效 */
    private volatile String cookie;

    AuthenticationInterceptor(String cookie) {
        Objects.requireNonNull(cookie, "cookie不为空");
        this.cookie = cookie;
    }

    /** 运行时更新 cookie（扫码登录成功后调用） */
    void updateCookie(String newCookie) {
        Objects.requireNonNull(newCookie, "cookie不为空");
        this.cookie = newCookie;
    }

    /**
     * 拦截HTTP请求并携带 cookie。
     * <p>以 {@code ?cookie=} <b>查询参数</b>传递（NeteaseCloudMusicApi 的标准用法，见主站 wukong 页面的
     * 可用实现），而不是 {@code Cookie:} 请求头——该 API 服务对两种方式的处理不同，
     * 头形式会被判未登录（803 回传的 cookie 是 Set-Cookie 原文拼接，query 形式服务端自己解析）。
     *
     * @param chain 请求链，用于构建和发送请求
     * @return Response 返回处理后的响应
     * @throws IOException 如果在处理请求过程中发生I/O错误
     */
    @Override
    public Response intercept(Chain chain) throws IOException {
        if (cookie.isBlank()) {
            // 未登录态：不带 cookie 参数（空的 cookie= 反而可能干扰 API 服务的匿名请求）
            return chain.proceed(chain.request());
        }
        okhttp3.HttpUrl url = chain.request().url().newBuilder()
                .addQueryParameter("cookie", cookie)
                .build();
        Request request = chain.request().newBuilder().url(url).build();
        return chain.proceed(request);
    }
}
