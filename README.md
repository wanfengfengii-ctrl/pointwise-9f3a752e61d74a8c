# 青槐社区拼布展校缝工作台

社区活动中心的教师用这套工作台把纸质量测转成试缝原单，桌员可在独立试缝桌离线登记实缝。布展员凭展件号核对签出时采用的原片、缝面和原执。

## 启动

在项目根目录使用 Python 3.11。两个程序均使用标准库，各自监听本机环回地址。把两个库放在同一指定临时目录中的两个不同文件。

```sh
quilt_dir=$(mktemp -d)
python3 -B -m issue.pages --db "$quilt_dir/teacher.sqlite" --seed --init-only
```

在两个终端分别启动服务。使用相同的 `quilt_dir` 路径，在另一终端先给该变量赋值。启动时会打印网页地址。

```sh
python3 -B -m issue.pages --db "$quilt_dir/teacher.sqlite" --port 8061
```

```sh
python3 -B -m bench.pages --db "$quilt_dir/bench.sqlite" --port 8062
```

教师台对应 `127.0.0.1:8061`，试缝桌对应 `127.0.0.1:8062`。再次初始化同一个教师样例库会跳过已登记的种子，保留人工增补和历史原件。新办展样可用空教师库启动，在首页先登记布片，再在点收页录入展览组给定的必展接缝。工作单固定后可原样重交。重新启动试缝桌会打开同一桌库并保留原单和实缝原执。

## 一天的办理

1. 教师登记或查看 Q01 的 A、B、C、D。A 与 D 轮廓同形，片号、双面说明和片修订各自独立。
2. 在量测页登记带原号的纸单数据。样例已登记 A–B 同向、B–C 反向与 C–D 反向。原量测和工作校样修订一并保存。
3. 选择 A、C 查看缝面。页面显示反向和 M-AB、M-BC 两条出处。再选择 C、D，查看直测出处。
4. 分别确认实际所见并下载两个原单。确认后可在试缝单历史按原号下载。
5. 在试缝桌上传原单。核对原片的正反说明、图样、修订和裁定缝面。
6. 可关闭教师台，照单实缝并在桌页登记实际缝面和办理号。下载原执，或用原办理号和实际缝面复领。
7. 恢复教师台后在 Q01 点收页先上传 A–C 的原执。页面仍列出欠收的 C–D。交回第二件后显示齐备。
8. 确认签出并记下展件号。教师更新工作图或重开服务后，布展员在教师首页按原展件号查回签出时的逐缝原片和原执。

## 公开接口

同一组入口提供 HTML 和业务 JSON。请求首选媒体类型设为 `application/json` 可读取结构化办理结果。普通提交为 UTF-8 URL 编码表单，上传为 `multipart/form-data`，下载返回 UTF-8 JSON 附件。展样号、片号、量测号和办理号使用至多 64 位字母、数字、下划线或短横线，首位为字母或数字。选片表单引用形如 `Q01/A`。页面提交使用表中字段。

| 台面 | 方法和路径 | 字段和结果 |
| --- | --- | --- |
| 教师 | `GET /pieces`、`GET /measure`、`GET /tickets`、`GET /exhibit` | `show`，查看原片、工作校样、原单历史或点收情况 |
| 教师 | `POST /pieces` | `show`、`piece_id`、`front`、`back`、`pattern`，登记不可变片修订并设为当前 |
| 教师 | `POST /measure` | `show`、`number`、`left`、`right`、`face`，登记量测并推进校样 |
| 教师 | `GET /preview` | `show`、`left`、`right`、可选 `revision`，查看缝面、欠据或矛盾及出处 |
| 教师 | `POST /issue` | 使用确认页的 `show`、`measure_revision`、`left`、`right`、`left_revision`、`right_revision` 和 `face` |
| 教师 | `GET /ticket` | `ticket_id`，下载冻结原试缝单 |
| 桌端 | `POST /load`、`GET /ticket` | 上传字段 `package`，或用 `ticket_id` 看已装原单 |
| 桌端 | `POST /stitch`、`GET /receipt` | 提交 `ticket_id`、`operation`、`face` 办理或重领，下载使用 `ticket_id` |
| 教师 | `POST /requirements` | `show`、`seams`，每行两个用英文逗号隔开的片号 |
| 教师 | `POST /receive`、`GET /received` | `show` 及上传字段 `receipt`，或按 `receipt_id` 回查已收原执 |
| 教师 | `POST /release`、`GET /show` | `show` 与 `confirm=1` 签出，或用 `item_id` 查展件 |

同向的表单值为 `same`，反向为 `reversed`。沿量测边用异或合并，两次反向为同向。选片不连通时报欠据。相关连通部分有冲突时报告原量测见证，阻止发行。可发行的校样采用最少量测边，同长按从所选起始片出发的原量测号序列确定。新校样或新片修订产生后须重新预览才能签发，已发行原单可按原号领取。

格式错误为 400，未知原片、校样、桌端原单和展件为 404。异展量测、不可签发的校样、同号异文、错面、已办异参、回件与发行错配和交展欠项为 409。点收按回件中的完整片对核齐本展样接缝，存在多份有效回件时使用最早点收的一份。签出件可按原号核对片修订、原单、发行号和实缝原执。

## 核验与演示

```sh
python3 -B check_project.py
python3 -B -m tests.test_workday
```

`check_project.py` 是平台物化时提供的标准回归入口，运行 `tests` 包内的完整 unittest 套件。演示经实际 HTTP 表单走承办流程，在临时目录开两个数据库，停止教师服务后实缝，再按回件先后点收、拒签、签出和重开查件。演示断言成功后输出校样和展件的 `POINTWISE_SCENARIO` 记录。断言失败时命令退出非零。
