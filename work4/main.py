from flask import Flask, render_template, request
import pandas as pd
import os

app = Flask(__name__)

# @app.route('/')
# def index():
#     return render_template('index.html')

@app.route('/')
def login():
    return render_template('login.html')

# @app.route('/query', methods = ['GET'])
# def query():
#     key = request.args.get('key')
#
#     # Implement your search engine here.
#     # Generate a list of search results.
#
#     results = [
#         {'title': '百度', 'url': 'https://www.baidu.com/', 'abstract': '百度，一个著名的搜索引擎'},
#         {'title': '哔哩哔哩', 'url': 'https://www.bilibili.com/', 'abstract': 'bilibili，弹幕视频网站'},
#         {'title': '知乎', 'url': 'https://www.zhihu.com/', 'abstract': '知识分享社区'}
#     ]
#
#     return render_template('res.html', key=key, results=results)

@app.route('/annotate', methods = ['GET'])
def annotate():
    userid = request.args.get('userid')
    file = open('cookie.txt', 'w')
    file.write(str(userid))
    file.close()

    if not os.path.isfile("{}.xlsx".format(userid)):
        #user_file = open('{}.txt'.format(userid), 'a')

        df = pd.read_excel('merged_annotation.xlsx')
        data_user = df[df['student_id'] == int(userid)]
        # print(data_user[0])
        data_user.to_excel("{}.xlsx".format(userid), sheet_name="query_doc", index=False)
        # user_file.write(dump(df[0]))
        # user_file.write(dump(data_user))
        # user_file.close()

    df = pd.read_excel('{}.xlsx'.format(userid))
    num_left = len(df[df['rel'] == -1])
    for i in range(len(df)):
        if df.loc[i]['rel'] == -1:
            urls = {'query': '{}'.format(df.loc[i]['query']), 'url': '{}'.format(df.loc[i]['url'])}
            break#

    # 构造标注表，从标注表中选未标注的第一个
    #urls = {'query': '中国人民大学 社会实践 学分认定', 'url': 'http://jiaowu.ruc.edu.cn/sjjx/gzzd1/8a5884b56af54bee8db63fedbe2dc3b4.htm'}
    #urls = {'query': '中国人民大学 冬奥志愿者', 'ulr': 'http://info.ruc.edu.cn/xwgg/xyxw/index4.htm'}
    return render_template('annotator.html', userid=userid, urls=urls, num_left=num_left)#在这里将文件中一行的url字典传进去，既包含query当前的链接的url.

@app.route('/next', methods = ['GET'])
def next():
    file = open('cookie.txt', 'r')
    userid = int(file.readline().strip('\n').strip())

    # <input type="text" name='rel' placeholder="输入您的标注...">

    rel = request.args.get('rel')

    if rel == None:
        rel = -1

    # 给标注表中第一个未标注的赋值
    # 从标注表中选下一个未标注的
    df = pd.read_excel('{}.xlsx'.format(userid))
    for i in range(len(df)):
        if df.loc[i]['rel'] == -1:
            # df_new = df
            # df_new.iloc[i]['rel'] = rel
            # df_new.to_excel("{}.xlsx".format(userid), sheet_name="query_doc", index=False)
            df.loc[i, 'rel'] = rel
            num_left = len(df[df['rel'] == -1])
            df.to_excel("{}.xlsx".format(userid), sheet_name="query_doc", index=False)
            if i < len(df) - 1:
                urls = {'query': '{}'.format(df.loc[i+1]['query']), 'url': '{}'.format(df.loc[i+1]['url'])}
                return render_template('annotator.html', userid=userid, urls=urls, num_left=num_left)
            else:
                return render_template('end.html')

    # urls = {'query': '中国人民大学',
    #         'url': 'http://youth.ruc.edu.cn/pphd/shsj/xfrd/4b67d56d102c454aba9fe472ef9468e0.htm'}
    # return render_template('annotator.html', userid=userid, urls=urls)

app.run(host='0.0.0.0', port=12345, debug=True)
