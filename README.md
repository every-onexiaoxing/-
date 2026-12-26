# 工学云 / 蘑菇丁 助手

多账号打卡 + 上下班排程 + 周报/日报/月报自动生成，支持接入 OpenAI 兼容大模型。
两种形态：**源码直跑**（Python）与 **单文件 exe**（免安装，双击即用）。

当前版本 **v1.3.0**（源码；release 目录的 exe 仍为 v1.2.0，尚未包含 v1.2.1 安全修复与后续界面/自动任务功能，需在 Windows 上用 `build_exe.bat` 重新构建）

---

## 一、能做什么

| 能力 | 说明 |
|---|---|
| 登录 | 账号密码登录，自动过滑块验证码，token 缓存复用（约 14 天） |
| 取数据 | 实习计划、单位、部门、岗位、带教师傅、今日打卡状态与明细、报告开关、字数上限、本月打卡地址 |
| 显示地址 | `addr` 打印该账号的配置地址 + 本月实际打卡地址（最近 5 条） |
| 自动打卡 | 上班 / 下班 / 按排程判定 / 常驻守护 / 只判定不提交；幂等，重复执行不会产生重复记录 |
| 周报 | 预览后确认提交，第 N 周自动推断 |
| 日报 / 月报 | 同上，按计划规则自动跳过未开启的类型 |
| AI 报告 | 接 OpenAI 兼容接口（`/v1/chat/completions`），失败自动回落内置模板 |
| 多账号 | 每个账号独立 token、计划号、冷却、作息；支持随机浮动与迟到补打窗口 |
| 自检 | `diag` 检查依赖、字体、验证码后端、报告抽样 |

---

## 二、快速开始

### A. 直接用 exe（Windows x64，推荐）

1. 下载 [`release/gongxueyun_lite.exe`](release/gongxueyun_lite.exe)（12.58 MB）与 [`release/config.json`](release/config.json)，放同一目录
2. 双击 exe 进菜单 → `8 账号管理` → `1 新增账号`（手机号、密码、打卡地址、经纬度、上下班时间）
3. 菜单 `1 登录`，再 `2 获取数据` 核对计划与岗位
4. 菜单 `3 自动打卡` → `4 常驻守护`，或挂系统计划任务

校验下载完整性：

```bat
certutil -hashfile gongxueyun_lite.exe SHA256
```

期望值见 [`release/SHA256SUMS.txt`](release/SHA256SUMS.txt)：
`274e7fddabc61bb61d28bc49f586815f441e7bd9795ed90793f8e80706b16ca9`

### B. 源码运行

```bash
pip install -r requirements.txt
python app.py            # 菜单
python app.py auto       # 命令行
```

Python 3.9+。`ddddocr` 只在走 ddddocr 验证码后端时才用到；缺失时自动降级到纯标准库后端。

---

## 三、两个版本

| 项目 | 精简版 | 完整版 |
|---|---|---|
| 文件 | `release/gongxueyun_lite.exe` | `gongxueyun.exe`（本地包 `gongxueyun_exe.zip`） |
| 体积 | 13,238,337 B（12.63 MB） | 173,444,659 B（165 MB） |
| 验证码 | `captcha_stdlib` 纯标准库 | `ddddocr` + 多尺度模板 |
| 依赖 | 无（内置 Python 运行时 + pycryptodome） | 无（额外内置 cv2 / numpy / Pillow / onnxruntime） |
| 识别率 | 中等，偶尔需换题重试 | 高 |
| 登录 / 打卡 / 报告 / AI | 一致 | 一致 |

完整版超出 GitHub 单文件 100 MB 上限，所以仓库只放精简版；完整版走本地包分发，或用第六节的命令自行重建。

---

## 四、配置

同目录 `config.json`（首启自动生成，菜单 `7` / `8` 会改写）：

```json
{
  "users": [
    {
      "name": "user1",
      "enabled": false,
      "phone": "",
      "password": "",
      "rolekey": "student",
      "planId": "",
      "location": {
        "address": "XX省XX市XX区XX路XX号",
        "latitude": "00.000000",
        "longitude": "000.000000",
        "province": "XX省",
        "city": "XX市",
        "country": "中国",
        "lastDetailAddress": "XX路XX号X幢"
      },
      "schedule": {
        "in_time": "08:30",
        "out_time": "17:30",
        "days": [1, 2, 3, 4, 5, 6, 7],
        "enable_in": true,
        "enable_out": true,
        "in_jitter_min": 5,
        "out_jitter_min": 5,
        "catch_up_min": 180
      },
      "captcha": {"enable": true, "max_try": 2, "min_score": 0.42},
      "report": {
        "style": "template",
        "min_len": 300,
        "llm": {"url": "", "key": "", "model": "gpt-4o-mini"}
      }
    }
  ],
  "ai": {"enable": false, "url": "", "key": "", "model": "gpt-4o-mini", "temperature": 0.8}
}
```

| 字段 | 含义 |
|---|---|
| `name` | 日志标识，`--user` 筛选键 |
| `enabled` | `false` 整条跳过 |
| `planId` | 留空首次自动拉取，结果写入 `state.json` |
| `location.address` | 原样写入考勤记录，必须与坐标同属一个地点 |
| `location.latitude` / `longitude` | 必须落在实习单位地理围栏内，差一点服务端回 `500 考勤失败` |
| `location.country` | 默认 `中国`，按账号走，不再写死 |
| `schedule.days` | 1=周一 … 7=周日 |
| `in_jitter_min` / `out_jitter_min` | 随机浮动分钟，按手机号+日期播种，当天固定 |
| `catch_up_min` | 迟到后仍可补打的窗口（分钟） |
| `report.style` | `template` 走内置句库，`llm` 走大模型 |

多账号 = `users` 数组再加一段，各自 `enabled: true`。

---

## 五、菜单与命令行

菜单：`python app.py` 或双击 exe。顶部显示账号启用/登录状态，菜单按
账号与数据、打卡、报告、系统分组；编号与旧版一致，另新增 `13 自检诊断`。
每项操作完成后按回车返回菜单，删除账号和清理残留会先确认。

```
账号与数据   1 登录   2 获取数据   8 账号管理   10 同步真实坐标
打卡         3 自动打卡（上班 / 下班 / 按排程 / 常驻守护 / 只判定）
报告         4 周报   5 日报   6 月报
系统         7 AI 设置   9 清理运行残留   11 Web 控制台
             12 验证码测试   13 自检诊断   14 自动任务设置
             0 退出
```

命令行（exe 与 py 通用，`app.py` ↔ `gongxueyun.exe`）：

```bash
login                 # 登录全部启用账号
users                 # 账号、登录态、冷却
data                  # 计划 / 岗位 / 今日记录 / 报告规则 / 地址
addr                  # 该账号地址（配置地址 + 本月打卡地址）
syncaddr              # 从本月打卡记录回填真实坐标到 config.json
syncaddr --dry        # 只打印将要写入的坐标，不改配置
enable --user user1   # 启用账号（写审计日志）
disable --user user1  # 停用账号（写审计日志）
state                 # 今日打卡状态
auto --dry            # 排程预演，不发写请求
auto                  # 按排程执行
in  --user user1      # 强制上班
out --user user1      # 强制下班
daemon                # 常驻，20 秒轮询
paper --rtype week    # 周报（day / month 同理）
paper --rtype week --dry --content "自定义正文"
captcha --image a.png --words 河,报,拿   # 离线测识别器
web --port 8765       # 启动本机 Web 控制台（打开终端打印的带 token 链接）
diag                  # 自检
clean                 # 清登录态 / 日志 / 报告草稿
```

`--user` 支持代号或手机号，逗号分隔多个。

Windows 计划任务：

```bat
schtasks /create /tn gxy_in  /tr "D:\gxy\gongxueyun.exe auto" /sc daily /st 08:35
schtasks /create /tn gxy_out /tr "D:\gxy\gongxueyun.exe auto" /sc daily /st 17:35
```

---

## 六、构建 exe

Windows 上双击或运行 `build_exe.bat` 构建精简版，`build_exe.bat full` 构建完整版，
产物在 `dist\`，脚本会打印 SHA256。手动构建命令如下：

```bash
pip install -r requirements.txt pyinstaller
```

精简版（12.6 MB，约 17 秒）：

```bash
pyinstaller --onefile --console --name gongxueyun_lite ^
  --exclude-module cv2 --exclude-module numpy --exclude-module PIL ^
  --exclude-module ddddocr --exclude-module onnxruntime --exclude-module scipy ^
  --exclude-module tkinter --exclude-module matplotlib --exclude-module PyQt5 ^
  --hidden-import Crypto.Cipher.AES --hidden-import Crypto.Util.Padding app.py
```

完整版（165 MB，约 50 秒）：

```bash
pyinstaller --onefile --console --name gongxueyun ^
  --collect-all ddddocr --collect-all onnxruntime --collect-all cv2 ^
  --hidden-import Crypto.Cipher.AES --hidden-import Crypto.Util.Padding ^
  --exclude-module tkinter --exclude-module matplotlib --exclude-module PyQt5 ^
  --exclude-module scipy app.py
```

---

## 七、接入大模型

`config.json` 的 `ai` 段，或菜单 `7`：

| 键 | 说明 |
|---|---|
| `enable` | true 时报告正文走模型 |
| `url` | 填到 `/v1` 这一层，程序自动拼 `/chat/completions` |
| `key` | API Key |
| `model` | `gpt-4o-mini` / `deepseek-chat` / `qwen-plus` 等 |

示例：`https://api.openai.com/v1`、`https://api.deepseek.com/v1`、自建中转 `/v1`。
调用失败自动回落模板，不会阻断提交。

---

## 八、报告规则

- 提交前先查计划规则，未开启的类型跳过
- 正文四段式：工作内容 / 学习收获 / 存在问题 / 下一步计划
- 模板模式：岗位名、部门、带教师傅、工作内容取自岗位信息；任务句库洗牌去重，种子 = 手机号 + 周期，同一周期结果一致
- 服务端单篇上限 8000 字，超长会被截断
- 提交前在终端预览全文，输 `y` 才提交，`n` 存 `report_*.txt` 草稿

---

## 九、目录

```
app.py               入口：菜单 + 命令行，读写 config.json
mgd_auto.py          主控：会话、排程、打卡、验证码链路、报告调度
gxy_v6.py            协议层：AES-128-ECB、sign、登录、打卡、报告、问卷
report_gen.py        周/日/月报生成（模板 + LLM + 问卷填空）
captcha_solver.py    ddddocr 点选识别（需 cv2 / numpy / Pillow）
captcha_stdlib.py    纯标准库验证码识别（PNG 解码 + TTF 光栅化 + IoU 匹配）
captcha_click.py     简化识别 + 手工坐标兜底
release/             精简版 exe、配置模板、使用说明、SHA256
run.bat / run.sh     启动器
requirements.txt     第三方依赖
config.example.json  配置模板（不含真实地址）
```

运行期文件：`config.json`（账号与 AI 配置）、`state.json`（token / 计划号 / 冷却）、`run.log`、`report_*.txt`。全部在 `.gitignore` 内。

---

## 十、排障

| 现象 | 处理 |
|---|---|
| 登录失败 520 | 账号或密码错，连续错锁 1 小时 |
| `cooling down` | 验证码连错触发限流，静默 15 分钟自动恢复 |
| `no practice plan` | 学校未分配计划，或 `planId` 填错 |
| `report disabled` | 该计划未开这类报告，多数学校只开周报 |
| 打卡成功但工时异常 | `in_time` / `out_time` 窗口太窄 |
| `500 考勤失败` | 坐标不在企业围栏内，或 address 与坐标不是同一地点；跑 `syncaddr` 回填 |
| `请下载最新版本APP` | 实际是 v5 接口已废弃，程序固定走 `/attendence/clock/v6/save`；看到这句说明请求打到了旧端点 |
| daemon 空转 | 账号被 pause 改成了 `enabled: false`；`app.py enable --user 手机号` 恢复，`run.log` 里有 `[audit]` 记录 |
| 精简版验证码连错 | 识别率有限，换完整版重试 |
| 杀软报毒 | PyInstaller 单文件常见误报，加白即可 |

---

## 十一、行为说明

- 每次写操作前先查当日状态，重复执行不会产生重复打卡
- 坐标与地址按 `config.json` 原样写入考勤记录，教师端可见
- 首次登录过一次滑块验证码，之后靠 `state.json` 的 token 复用（约 14 天）
- `config.json` / `state.json` 含明文密码、API Key 与 token；程序以原子写入并尽量收紧为仅所有者可读写，仍请勿分享、同步到公开仓库或发给他人
- 登录态按手机号绑定：更换账号手机号或密码后旧登录态失效，需要重新登录
- daemon 每分钟重新读取 `config.json`，停用账号后下一分钟即停止处理；同一目录只允许一个 daemon 实例
- `config.example.json` 与 `config.json` 模板中的地址、坐标均为占位串，填入自己的实地信息

---

## 十二、坐标与围栏（v1.1.0）

平台对打卡点做地理围栏校验：`latitude` / `longitude` 必须落在实习单位围栏内，
`address` 必须与坐标同属一个地点，否则返回 `{"code": 500, "msg": "考勤失败"}`。
空白坐标现在会在提交前被拦住，不会再打到服务端。

拿真实坐标（推荐）：

```bash
python app.py syncaddr            # 从 /attendence/clock/v2/listSynchro 回填
python app.py syncaddr --dry      # 只预览
```

它会取本月打卡记录里第一条带经纬度的记录，把 `address / latitude / longitude /
province / city / country / lastDetailAddress` 一起写进 `config.json`，并打印改动前后对比。
新账号第一次登录后先跑一次 `syncaddr`，再打卡。

签名一致性：v6 打卡签名是
`md5(device + type + planId + userId + address + SALT)`，
`device` 与 `address` 只要与请求体不一致就 500，所以坐标、地址、签名三者必须同源。

## 十三、Web 控制台（v1.2.0）

纯标准库，单文件，默认只绑本机回环。启动时终端会打印一条带随机访问令牌的链接，
用浏览器打开该链接后会写入 HttpOnly cookie 并跳转到无令牌地址；不要分享这条链接。
所有页面和 API 都需要该令牌，并校验 Host / Origin。绑定非回环地址时必须先设置
`GXY_WEB_TOKEN`（或传 `--web-token`），否则程序拒绝启动。

```bash
python app.py web                 # 打开终端打印的带 token 链接
python app.py web --port 8765
```

六个页签，去掉多余项，只留核心链路：

| 页签 | 内容 |
|---|---|
| 概览 | 版本 / 账号数 / 验证码后端 / 诊断 JSON，4 张状态卡 |
| 账号 | 增删改、启停、登录态与冷却徽标；编辑表单含地址 / 坐标 / 上下班 / 星期 / 滑块 x |
| 打卡与数据 | 登录、取数据、今日状态、地址、回填坐标、上/下班打卡、按排程、只判定 |
| 报告 | 周/日/月报：生成预览 → 文本框编辑 → 提交 |
| 验证码 | 上传图片离线识别 + 选账号从平台取题并识别，结果 JSON（后端、分数、耗时、点位） |
| 日志 | `run.log` 最近 200 行，5 秒自动刷新 |

接口：

```
GET  /api/overview            账号列表（密码不回传）、后端、诊断
GET  /api/diag                仅诊断
GET  /api/log?n=200           日志尾部
POST /api/user/save|delete|toggle
POST /api/action              {name, action, dry}
POST /api/paper               {name, rtype}            预览
POST /api/paper/submit        {name, rtype, content}   提交
POST /api/captcha/solve       {image(b64), words, prefer}
POST /api/captcha/fetch       {name}                   取题并识别
```

所有写操作串行加锁；异常统一返回 `{"ok":false,"error":"..."}`，不会把栈抛给前端。

## 十四、验证码模块（v1.2.0）

`captcha_runner.py` 是唯一入口，控制台、Web、打卡链路共用：

| 能力 | 行为 |
|---|---|
| 后端顺序 | `ddddocr` → `captcha_stdlib`，缺 cv2 自动跳过前者 |
| 边界钳制 | 点位夹到 310×155 内并取整 |
| 数量校验 | 命中点数必须等于词数，否则判失败并带原因 |
| 阈值 | 仅对 ddddocr 生效（`captcha.min_score`） |
| 结构化返回 | `ok / points / score / backend / ms / error` |
| 滑块兜底 | 无 cv2 时读 `captcha.slider_x`，或终端交互输入像素值 |

```bash
python app.py captcha --image a.png --words 河,报,拿     # 单次输出
python -c "import captcha_runner as C, json; print(json.dumps(C.selftest()))"
```

## 十五、交流与反馈

| 渠道 | 地址 |
|---|---|
| 交流群 | https://t.me/xiaotd123456 |
| 联系邮箱 | velmablack871106@outlook.com |

问题反馈请附：`diag` 输出、报错原文、系统版本。
