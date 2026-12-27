# 工学云 / 蘑菇丁 助手 v1.4.0（release）

可直接下载运行的精简版（Windows x64，单文件，免安装 Python）。

| 项 | 值 |
|---|---|
| 文件 | `gongxueyun_lite.exe` |
| 大小 | 70187253 字节（66.94 MB） |
| SHA256 | `400b09e59294f326c64e214c3f8ec97c6f7e98a7e971014bf650eff57eb8b3a2` |
| MD5 | `8ad66c3e2a11318021699db835add03f` |
| 构建 | PyInstaller 6.22.3 / Python 3.12.10 / GitHub Actions (windows-latest) |

## 校验

```bat
certutil -hashfile gongxueyun_lite.exe SHA256
```

## 用法

1. 下载 `gongxueyun_lite.exe` 与 `config.json` 放到同一个目录
2. 双击 exe 进菜单 → `8` 新增账号 → `1` 登录
3. 详见 `使用说明.txt`

## 与完整版的差异

完整版 165 MB 内含 ddddocr + onnxruntime，验证码识别率更高，超出 GitHub 单文件 100 MB 上限，
走本地包 `gongxueyun_exe.zip` 分发，或自行按 README 第四节重建。

本目录这版去掉 cv2 / numpy / Pillow / ddddocr / onnxruntime，
验证码改由 `captcha_stdlib`（纯标准库）处理，其余功能一致。

---

## 附、交流与反馈

| 渠道 | 地址 |
|---|---|
| 交流群 | https://t.me/xiaotd123456 |
| 联系邮箱 | velmablack871106@outlook.com |

问题反馈请附：`diag` 输出、报错原文、系统版本。
