# Annotator

A simple annotator using Flask.

## 2026 年作业 4 分配

- 名单来自今年考勤表，共 43 位同学。
- 合并全班 86 个 run 中每个 query 的 Top 5，对同一 query 的 URL 原文去重。
- 共 168 个 query、15,054 个 query-doc pair，每个 pair 分配给一位同学。
- 按 pair 数均分：39 人各 350 对，4 人各 351 对。351 对的同学是张世毅、王安栋、戴行健、闫博文。
- 每人涉及 4–7 个 query，其中可能包含部分文档。同一 query 的 pair 可能分给两位同学；每人只需完成自己学号对应的任务。
- `merged_annotation.xlsx` 是今年的待标注数据，列名沿用 `student_id、query、url、rel`，`rel=-1` 表示未标注。
- `分配名单.csv` 列出每人的 pair 数和涉及的 query 数。

在本文件所在目录安装依赖并启动：

```sh
python -m pip install -r requirements.txt
python main.py
```

然后打开 http://localhost:12345，输入本人学号即可开始。程序会生成本人的 `学号.xlsx`；中断后使用同一份文件和同一学号继续。完成后提交本人生成的 `学号.xlsx`。

## Requirements

```
flask
pandas
openpyxl
```

## Quick Start
运行main.py
然后在浏览器中打开 http://localhost:12345
在初始页面输入userid（学号）后，开始标注
标注页面会显示userid、当前的query、待标注的页面，选择相关性标注之后，点击"Next"跳至下一个标注
（标注页面底部还会显示剩余多少页面待标注）
标注完成后，会跳转至"end.html"
将annotator文件夹中“学号.xlsx”文件上传至obe

注1：若标注过程中发生了意外中断，请重新在浏览器打开 http://localhost:12345，再次输入学号后，可以从中断处接着标注。不过还是尽量不要尝试噢: ) 
注2：若标注过程中出现打不开待标注的网页“ruc.edu.cn拒绝访问”，可以尝试不点击任何相关标注，直接点"Next"进行刷新....实在打不开待标注的网页的话，就标0吧....
