# v1.1.0

坐标围栏校验与账号启停的两处硬伤修复，外加一个直接可用的坐标回填命令。

## 修复

**1. 打卡坐标必须落在企业围栏内**
`latitude` / `longitude` 只要偏离实习单位围栏，服务端回 `{"code": 500, "msg": "考勤失败"}`，
而且 `address` 必须与坐标同属一个地点（v6 签名是 `md5(device + type + planId + userId + address + SALT)`，
地址改了签名就变）。现在提交前先校验：

- 纬度或经度为空 → 本地直接拦住，日志写 `location missing: latitude/longitude empty, punch aborted`
- `address` 为空 → 同样拦住
- 服务端回 `考勤失败` → 日志追加围栏/字段不匹配的提示

**2. 新增 `syncaddr`：从平台读回真实坐标**
取 `/attendence/clock/v2/listSynchro` 本月第一条带经纬度的记录，
把 `address / latitude / longitude / province / city / country / lastDetailAddress`
写回 `config.json`，并打印改动前后 JSON。`--dry` 只预览。

```bash
python app.py syncaddr
python app.py syncaddr --dry
```

**3. `country` 不再写死**
`location.country` 随账号走，缺省回退 `中国`；打卡报文与 `addr` 输出都用它。

**4. 账号被 pause 成 `enabled: false` 导致 daemon 空转**
新增启停命令与审计：

```bash
python app.py enable  --user 138xxxxxxxx
python app.py disable --user user1
```

每次改动写一行到 `run.log`：`[audit] <name> <phone> enabled=<bool> src=cli`。
`daemon` 在无启用账号时直接报错退出，不再空转。

**5. v5 接口废弃的误导文案**
`/attendence/clock/v5/save` 一律回「请到应用商店…下载最新版本APP」，这句话与版本无关。
程序固定走 `/attendence/clock/v6/save`；一旦日志里出现该文案，会额外打印「endpoint deprecated」提示。

## 变化

| 项目 | v1.0.0 | v1.1.0 |
|---|---|---|
| 打卡前坐标校验 | 无 | 有，空坐标本地拦截 |
| 真实坐标获取 | 手工抄 | `syncaddr` 自动回填 |
| `country` | 写死 `中国` | 按账号，缺省 `中国` |
| 账号启停 | 只能手改 JSON | `enable` / `disable` + 审计日志 |
| daemon 无账号 | 静默空转 | 报错退出 |
| 菜单 | 1–9 | 1–10（新增同步坐标） |

## 校验

```
gongxueyun_lite.exe  单文件 12.6 MB，SHA256 见 release/SHA256SUMS.txt
公钥/私钥          ssh-ed25519 gongxueyun-deploy
```

## 交流

- 交流群 https://t.me/xiaotd123456
- 联系 velmablack871106@outlook.com
