# v1.2.0

Web 控制台 + 统一验证码流水线 + 控制台交互整理。

## Web 控制台（新增，纯标准库）

```bash
python app.py web                 # http://127.0.0.1:8765/
python app.py web --port 8765
gongxueyun_lite.exe web           # exe 同样可用
```

- 只绑 127.0.0.1，本机可访问
- 六个页签：概览 / 账号 / 打卡与数据 / 报告 / 验证码 / 日志
- 账号：增删改启停，密码只写不读；登录态、冷却徽标
- 打卡与数据：登录、取数据、今日状态、地址、回填坐标、上/下班、按排程、只判定
- 报告：生成预览 → 文本框可编辑 → 提交
- 验证码：上传图片离线识别；选账号从平台取题并识别
- 日志：run.log 最近 200 行，5 秒自动刷新
- 全部写操作串行加锁，异常统一 `{ok:false,error:...}`

## 验证码模块（captcha_runner）

- 后端顺序：ddddocr → captcha_stdlib，自动跳过不可用后端
- 点位钳制 310x155，数量必须等于词数
- 结构化返回 ok / points / score / backend / ms / error
- 单入口：控制台、Web、打卡链路共用
- 滑块无 cv2 时支持 `captcha.slider_x` 或终端输入

## 控制台

- 菜单 11 Web 控制台、12 验证码测试（离线识图）
- 新增命令 `web`，`--port` / `--host`
- diag 增加 backends 行
- 版本号统一 1.2.0（菜单头 + diag + /api/overview）

## 兼容性

- config.json 结构不变（仅多一个可选 `captcha.slider_x`）
- 1.1.x 的 users.json / state.json 直接可用
- 两版 exe 均内置 web_server 与 captcha_runner
