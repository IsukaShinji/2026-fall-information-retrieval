# C0 边界样本逐条判定

- 样本数：20
- 判定口径：段落边界若落在表格行内部（非行首/行尾）记为表格断裂；落在列表项内部记为列表断裂。
- offset 相对 doc_text；表格按行拆并把表头写入 heading_path；列表项不拆散引导句。

## 1. a144d47f22  tables=1 rows=1 lists=0 paras=1 max_len=84
- URL: http://jjll.ruc.edu.cn/CN/lexeme/showArticleByLexeme.do?articleID=11963
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 2. ac2d6200cc  tables=2 rows=2 lists=6 paras=38 max_len=397
- URL: http://sociologyol.ruc.edu.cn/shxyj/fzshx/qtfz/fac838e1b3cb4d0bb7338f2fb6887fcd.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 3. ddaa2d34d4  tables=1 rows=1 lists=0 paras=1 max_len=87
- URL: https://shjs.ruc.edu.cn/CN/lexeme/showArticleByLexeme.do?articleID=348
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 4. e222bcb54d  tables=3 rows=23 lists=7 paras=5 max_len=764
- URL: https://qsyj.ruc.edu.cn/CN/Y2023/V0/I6/40
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: [{"kind": "table", "reason": "oversize_table_rows_with_header", "parts": 2, "header": "[1] | 高 波. 清代儒学对世界起源时间的认识演变——以清初、清末两次西学输入为背景 [J]. 清史研究, 2026, 0(4): 52-63."}]

## 5. e183f394b6  tables=1 rows=1 lists=0 paras=19 max_len=396
- URL: http://idke.ruc.edu.cn/Home/Activities/Highlights/2021Highlights/index.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 6. 163037f8a4  tables=1 rows=1 lists=0 paras=1 max_len=93
- URL: http://jjll.ruc.edu.cn/CN/lexeme/showArticleByLexeme.do?articleID=12150
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 7. da00124604  tables=3 rows=9 lists=10 paras=2 max_len=385
- URL: http://jjll.ruc.edu.cn/CN/Y2005/V/I6/39
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 8. ca089c870e  tables=3 rows=9 lists=6 paras=3 max_len=230
- URL: https://qsyj.ruc.edu.cn/EN/Y1985/V0/I2/51
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 9. c05d8a81f0  tables=2 rows=2 lists=0 paras=2 max_len=1591
- URL: https://rkyj.ruc.edu.cn/EN/article/advancedSearchResult.do?searchSQL=(((Li%20Enping[Author])%20AND%201[Journal])%20AND%20year[Order])
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: [{"kind": "table", "reason": "oversize_table_rows_with_header", "parts": 1, "header": "Search within results (((Li Enping[Author]) AND 1[Journal]) AND year[Order]) AND"}]

## 10. 455c1e8d02  tables=41 rows=44 lists=0 paras=19 max_len=821
- URL: http://cjjc.ruc.edu.cn/CN/Y2023/V45/I5/75
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: [{"kind": "table", "reason": "oversize_table_rows_with_header", "parts": 1, "header": "[36] | Shan, W. ( 2018 ). Post-materialism: what divides youth in Hong Kong, Tai"}]

## 11. bf4b092acd  tables=0 rows=0 lists=27 paras=3 max_len=208
- URL: http://sard.ruc.edu.cn/xysy/tzgg/5b6aaebe3d8c4541a7755cb8e9d67ccb.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 12. 9aa4034f64  tables=0 rows=0 lists=6 paras=4 max_len=296
- URL: http://www.imi.ruc.edu.cn/bf/qzx/WORKINGPAPER45/778a44ceafea4c64b2cededcc89304c8.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 13. 149215676e  tables=0 rows=0 lists=5 paras=5 max_len=364
- URL: http://rus.ruc.edu.cn/zkyj/zkgd/e58b521189d64311b104cc86a560b896.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 14. 1dcc39121f  tables=0 rows=0 lists=32 paras=14 max_len=365
- URL: http://rdcy.ruc.edu.cn/zw/xw/jrgd/index300.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 15. d5b4f0c114  tables=0 rows=0 lists=27 paras=17 max_len=390
- URL: http://sard.ruc.edu.cn/dtgz/txgz/e52233b65b7c4986beaea4f53bf1a577.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 16. 42e67bbe34  tables=0 rows=0 lists=12 paras=5 max_len=279
- URL: http://rdcy.ruc.edu.cn/zw/jszy/lyc/grzllyc/b22b63e5093c41b48d57b153ca19b9c7.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 17. f9caf9a912  tables=0 rows=0 lists=7 paras=9 max_len=337
- URL: https://irm.ruc.edu.cn/publish/irm/xydt/xyxw/919e458110464a65a64821de6242c40f.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 18. 01f5a57ffb  tables=0 rows=0 lists=4 paras=6 max_len=330
- URL: http://ae.ruc.edu.cn/xwzx/xydt/f518f85d0c584daeb46d92600c3c5e1b.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 19. 674e808f4a  tables=0 rows=0 lists=4 paras=1 max_len=162
- URL: http://ier.ruc.edu.cn/ltzj/hgjjrdwtyth/2021n1/dsssqjsgxdsjyssctzylj/qzqc34/index.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []

## 20. 353be36564  tables=0 rows=0 lists=27 paras=4 max_len=364
- URL: http://sard.ruc.edu.cn/xysy/xydt/8348193710de40e78752d71a21331acc.htm
- 判定：PASS：未见表格/列表断裂（表格断裂 0，列表断裂 0）
- splits: []
