package com.hoppinzq.controller;

import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;

/**
 * 根路径重定向到内置控制台（static/index.html）。
 * <p>static-path-pattern 配置为 /static/** 后，欢迎页不会自动映射到根路径，这里补上。
 *
 * @author hoppinzq
 */
@Controller
public class HomeController {

    @GetMapping("/")
    public String index() {
        return "redirect:/static/index.html";
    }
}
