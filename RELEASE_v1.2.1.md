# v1.2.1（安全修复，源码）

> release 目录中的 `gongxueyun_lite.exe` 仍为 v1.2.0，尚未包含本版修复；
> 重新构建并更新 SHA256 前，请不要把旧 exe 当作已修复版本分发。

## 修复

- Web 控制台：随机访问令牌 + HttpOnly cookie 鉴权，校验 Host / Origin 与
  自定义请求头，限制请求体大小；绑定非回环地址时必须设置 `GXY_WEB_TOKEN`
  或 `--web-token`，否则拒绝启动
- Web 页面：账号名、手机号、地址等改为 DOM `textContent` 渲染，修复存储型 XSS
- `pii_scan.py`：移除仓库内可逆编码的个人信息 denylist，改为读取本地私有
  `.pii-denylist.local`（已加入 `.gitignore`），扫描输出对命中值脱敏
- 移除验证码脚本中写死的默认 planId；`session.json` 等敏感运行文件加入 `.gitignore`
- `config.json` / `state.json` 改为原子写入并尽量收紧文件权限；
  终端输入密码与 API Key 时不再回显
- 登录态、计划与冷却按手机号绑定，更换手机号或密码后旧登录态失效
- daemon 每分钟重新读取配置（停用账号可及时生效），并加单实例锁

## 注意

- 从当前文件删除个人信息不能抹掉既有 Git 历史；如需彻底清理，需要单独做
  历史重写并强制推送，所有克隆都需要重新拉取。
- 升级后首次运行可能需要重新登录一次（旧版按代号保存的登录态不再复用）。
