// animal-island-ui 的 ./style 只导出打包好的 CSS，不带类型声明。
// 这里补一个副作用模块声明，让 tsc 接受入口处的 `import 'animal-island-ui/style'`。
declare module 'animal-island-ui/style';