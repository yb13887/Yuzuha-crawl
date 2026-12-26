import os,sys,re,queue,threading,time
from pathlib import Path
from urllib.parse import urlsplit,quote
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'vendor'))
from playwright.sync_api import sync_playwright
from yt_dlp import YoutubeDL
OUT=ROOT/'Videos'
OUT.mkdir(exist_ok=True)
jobs=queue.Queue()
events=queue.Queue()

def canonical(s):
    try: u=urlsplit(s)
    except ValueError: return
    if u.scheme!='https': return
    if u.hostname in ('www.tiktok.com','tiktok.com','m.tiktok.com','vm.tiktok.com','vt.tiktok.com'):
        if re.fullmatch(r'/@[\w.-]+/video/\d+/?',u.path):
            return 'https://www.tiktok.com'+u.path.rstrip('/')
        if re.fullmatch(r'/t/[\w-]+/?',u.path) or (u.hostname in ('vm.tiktok.com','vt.tiktok.com') and re.fullmatch(r'/[\w-]+/?',u.path)):
            return 'https://'+u.hostname+u.path
    if u.hostname in ('instagram.com','www.instagram.com'):
        m=re.fullmatch(r'/(?:[\w.]+/)?(reels?|p)/([\w-]+)/?',u.path)
        if m: return 'https://www.instagram.com/'+('p' if m[1]=='p' else 'reel')+'/'+m[2]+'/'

def _build_opts(progress,noplaylist):
    last=[0.0]
    def report(event):
        if not progress or event['status']!='downloading' or time.monotonic()-last[0]<0.4: return
        last[0]=time.monotonic()
        meta=event.get('info_dict',{})
        label='音轨' if meta.get('vcodec')=='none' else '视频'
        progress(label,event.get('downloaded_bytes',0),event.get('total_bytes') or event.get('total_bytes_estimate'))
    def post(event):
        if progress and event.get('postprocessor')=='Merger' and event.get('status')=='started':
            progress('合并音视频',0,None)
    return dict(quiet=True,noprogress=True,no_warnings=True,noplaylist=noplaylist,socket_timeout=15,retries=1,
        continuedl=True,fragment_retries=1,skip_unavailable_fragments=False,
        progress_hooks=[report],postprocessor_hooks=[post],
        extractor_retries=1,windowsfilenames=True,overwrites=False,
        outtmpl=str(OUT/'%(extractor)s_%(id)s.%(ext)s'),
        format='bv*+ba/b/bv',format_sort=['res','ext:mp4:m4a'],merge_output_format='mp4/mkv')

def _set_cookies(y,cookies):
    jar=__import__('http.cookiejar',fromlist=['Cookie']).Cookie
    for c in cookies:
        y.cookiejar.set_cookie(jar(
            0,c['name'],c['value'],None,False,c['domain'],True,c['domain'].startswith('.'),
            c['path'],True,c['secure'],None,True,None,None,{}))

def process(url,save,cookies,progress=None):
    with YoutubeDL(_build_opts(progress,True)) as y:
        _set_cookies(y,cookies)
        info=y.extract_info(url,download=save)
        if not info or info.get('entries') is not None: raise ValueError('请使用单条视频链接')
        result=dict(title=(info.get('title') or '')[:95],views=info.get('view_count'),
            likes=info.get('like_count'),date=info.get('upload_date'),status='已保存' if save else '已读取')
        if save:
            final=(info.get('requested_downloads') or [info])[0]
            result.update(filepath=final.get('filepath') or y.prepare_filename(info),
                duration=info.get('duration'),audio=final.get('acodec') not in (None,'none','unknown'))
        return result

def process_post(url,save,cookies,progress=None):
    """整条帖子解析：单视频行为与 process 一致；多视频帖子返回全部已保存文件 files。"""
    with YoutubeDL(_build_opts(progress,False)) as y:
        _set_cookies(y,cookies)
        info=y.extract_info(url,download=save)
        if not info: raise ValueError('无可用内容')
        result=dict(title=(info.get('title') or '')[:95],views=info.get('view_count'),
            likes=info.get('like_count'),date=info.get('upload_date'),status='已保存' if save else '已读取')
        entries=info.get('entries')
        if entries is not None:
            items=[e for e in entries if e]
            if not items: raise ValueError('无可用内容')
            if not result['title']: result['title']=(items[0].get('title') or '')[:95]
            for k in ('view_count','like_count','upload_date'):
                if result.get(k) is None:
                    for e in items:
                        if e.get(k) is not None: result[k]=e.get(k); break
            if save:
                files=[]
                for e in items:
                    rds=e.get('requested_downloads') or []
                    for rd in rds:
                        fp=rd.get('filepath') or rd.get('_filename')
                        if fp: files.append(fp)
                    if not rds:
                        fp=e.get('filepath') or e.get('_filename')
                        if fp: files.append(fp)
                result['files']=list(dict.fromkeys(files))
            return result
        if save:
            final=(info.get('requested_downloads') or [info])[0]
            result.update(filepath=final.get('filepath') or y.prepare_filename(info),
                duration=info.get('duration'),audio=final.get('acodec') not in (None,'none','unknown'))
        return result

def worker():
    while True:
        url,save,cookies=jobs.get()
        events.put(dict(url=url,status='保存中…' if save else '读取中…'))
        try: result=process(url,save,cookies)
        except Exception as e:
            msg=str(e).lower()
            reason='平台限制或需要登录' if any(x in msg for x in ('login','cookies','rate-limit','403','429')) else '请检查网络或原视频'
            result=dict(status='失败 · '+reason)
        events.put(dict(url=url,**result))
        time.sleep(1.5)

def search_url(site,word):
    if site=='tk': return 'https://www.tiktok.com/search/video?q='+quote(word,safe='')
    tag=''.join(word.lstrip('#').split())
    if not re.fullmatch(r'[\w.]+',tag) or tag in ('.','..'): raise ValueError('Instagram 请输入话题词')
    return 'https://www.instagram.com/explore/tags/'+quote(tag)+'/'

def collect(page):
    return page.locator('a[href*="/video/"],a[href*="/reel/"],a[href*="/reels/"],a[href*="/p/"]').evaluate_all("""els=>els.map(a=>[a.href,(a.querySelector('img')?.alt||a.innerText||'').slice(0,85)])""")

def main():
    threading.Thread(target=worker,daemon=True).start()
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=False)
        ui=browser.new_page(no_viewport=True)
        ui.goto((ROOT/'index.html').as_uri())
        home=ui.url
        ctx=browser.new_context(no_viewport=True)
        known=set()
        def show(msg): ui.evaluate('s=>notice(s)',msg)
        def add(pairs):
            new=[]
            for raw,title in pairs:
                url=canonical(raw)
                if url and url not in known:
                    new.append(dict(url=url,title=title,status='待分析'))
                    known.add(url)
            ui.evaluate('rows=>insertRows(rows)',new)
            show(f'新增 {len(new)} 条，已自动去重。请选择视频并点击「分析数据」。' if new else '没有新链接。请确认已显示视频，向下滚动后再采集。')
        while not ui.is_closed() and ui.url==home:
            try:
                updates=[]
                while not events.empty(): updates.append(events.get())
                if updates: ui.evaluate('rows=>insertRows(rows)',updates)
                cmd=ui.evaluate('window.actions.shift()')
                if not cmd:
                    ui.wait_for_timeout(200)
                    continue
                op=cmd['op']
                if op=='search':
                    url=search_url(cmd['site'],cmd['word'])
                    page=ctx.new_page()
                    page.goto(url,wait_until='commit',timeout=20000)
                    show('在搜索标签页浏览结果，回到此页点击「采集页面」。')
                elif op=='collect':
                    pairs=[]
                    for page in ctx.pages:
                        if urlsplit(page.url).hostname in ('www.tiktok.com','tiktok.com','www.instagram.com','instagram.com'):
                            pairs.extend(collect(page))
                    add(pairs)
                elif op=='paste':
                    add([(x,'') for x in re.findall(r'https://[a-zA-Z0-9._/@-]+',cmd['text'])])
                elif op=='folder': os.startfile(OUT)
                elif op=='open' and cmd['url'] in known:
                    ctx.new_page().goto(cmd['url'],wait_until='commit')
                elif op in ('save','read'):
                    for url in cmd['urls']:
                        if url in known:
                            jobs.put((url,op=='save',ctx.cookies([url]) if cmd['auth'] else []))
                    show('已加入队列，逐条处理。请保持窗口打开。')
            except Exception as e:
                if ui.is_closed() or not browser.is_connected(): break
                show(str(e)[:110])
        browser.close()
if __name__=='__main__': main()
