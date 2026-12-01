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
     * 拦截HTTP请求并添加cookie。
     *
     * @param chain 请求链，用于构建和发送请求
     * @return Response 返回处理后的响应
     * @throws IOException 如果在处理请求过程中发生I/O错误
     */
    @Override
    public Response intercept(Chain chain) throws IOException {
        Request request = chain.request()
                .newBuilder()
                .addHeader("Cookie", cookie)
                .build();
        return chain.proceed(request);
    }
}
