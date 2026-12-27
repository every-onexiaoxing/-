# 工学云 / 蘑菇丁 助手 v1.4.0

> release 目录中的 `gongxueyun_lite.exe` 已同步更新为 v1.4.0（66.94 MB，SHA256 `400b09e59294f326c64e214c3f8ec97c6f7e98a7e971014bf650eff57eb8b3a2`）。

## 验证码识别升级（ddddocr 内置进 exe）

- 点选验证码改用 [ddddocr](https://github.com/sml2h3/ddddocr) 检测 + OCR 分类：
  多尺度检测候选框，逐框多旋转角 OCR 打分，全排列指派目标字，
  不再依赖 Windows 字体模板匹配
- exe 内置 ddddocr 检测模型与 OCR 模型，精简版即可高识别率，
  纯标准库后端保留为兜底
- 登录滑块改 numpy 边缘归一化互相关自动定位，exe 无需手填 slider_x
- 体积优化：不打包 OpenCV（PIL/numpy 垫片替代 ddddocr 内部的
  imdecode/resize），不带 54 MB 的 beta 模型，exe 控制在 100 MB 内
- `diag` 显示 ddddocr 检测/OCR 自检结果；旧 cv2 模板实现已移除
  （captcha_click.py 改为薄封装）
