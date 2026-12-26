import sys,json,base64,datetime,subprocess,contextlib,re,os,time,shutil,urllib.request,traceback
import app
from urllib.parse import urlsplit,urlunsplit
from pathlib import Path

def emit(**data):
    print(json.dumps(data,ensure_ascii=True),flush=True)

class InvalidMedia(Exception): pass

def verify(path,duration=0,audio=False):
    if not Path(path).is_file(): raise InvalidMedia('未找到输出文件')
    try:
        result=subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_type,duration,width,height:format=duration','-of','json',str(path)],timeout=30)
        meta=json.loads(result)
        v=next(s for s in meta['streams'] if s['codec_type']=='video')
        length=float(v.get('duration') or meta['format']['duration'])
        sound=any(s['codec_type']=='audio' for s in meta['streams'])
        if v['width']<1 or v['height']<1 or length<=0 or (duration and abs(length-float(duration))>2):
            raise InvalidMedia('视频时长异常')
        if audio and not sound: raise InvalidMedia('缺少预期音轨')
        return f"{v['width']}×{v['height']} · "+('有声' if sound else '无音轨')
    except (KeyError,StopIteration,ValueError,subprocess.CalledProcessError) as e:
        raise InvalidMedia('文件不完整或损坏') from e

def failure(err):
    if isinstance(err,InvalidMedia): return str(err)
    msg=str(err).lower()
    if '403' in msg or 'forbidden' in msg: return '平台拒绝访问'
    if 'private' in msg or 'permission' in msg: return '无访问权限'
    if 'login' in msg or '401' in msg or 'sign in' in msg: return '需要登录'
    if '404' in msg or 'not available' in msg: return '原帖不可用'
    if 'timed out' in msg or 'timeout' in msg: return '请求超时'
    if 'no space' in msg or getattr(err,'errno',0)==28: return '磁盘空间不足'
    if isinstance(err,PermissionError): return '无法写入文件'
    if 'ffmpeg' in msg or 'ffprobe' in msg: return '检查 FFmpeg'
    if 'format' in msg or 'drm' in msg: return '无可用下载格式'
    if '单条视频' in msg: return '请选择单条视频'
    return '失败 · 请检查原帖'

class Limited(Exception): pass

def check_limit(tab,response):
    if (response and response.status==429) or tab.get_by_text(re.compile(
            r'访问频繁|操作过于频繁|尝试次数过多|too many (requests|attempts)|visiting.*too frequently',re.I
            )).first.is_visible():
        raise Limited()

def _tiktok_stream(tab,url,save,media,progress=None):
    """元数据脚本缺失时的纯播放流回退：直接保存浏览器已经加载的视频响应。"""
    m=re.search(r'/video/(\d+)',url)
    vid=m.group(1) if m else str(int(time.time()))
    start=time.time(); dom=''
    while time.time()-start<14:
        try:
            dom=tab.evaluate("()=>{const v=document.querySelector('video');return v?(v.currentSrc||v.src||''):''}") or ''
        except Exception: dom=''
        if media and time.time()-start>1.5: break
        tab.wait_for_timeout(500)
    title=''
    try: title=(tab.locator('meta[property="og:title"]').first.get_attribute('content') or '').strip()
    except Exception: pass
    if not title:
        try: title=tab.title()
        except Exception: title=''
    title=(title or f'TikTok {vid}')[:90]
    if not save: return dict(title=title,views=None,likes=None,date=None,status='已读取')
    u=next((x for _,x in sorted(media,reverse=True) if x.startswith('http')),'')
    if not u and dom.startswith('http'): u=dom
    if not u: raise InvalidMedia('未找到可下载的视频流')
    dest=app.OUT/f'TikTok_{vid}.mp4'
    if dest.exists():
        try:
            return dict(title=title,views=None,likes=None,date=None,status='已保存',detail=verify(dest,0))
        except InvalidMedia:
            try: dest.unlink()
            except Exception: pass
    size=tab.evaluate("""async u=>{let r=await fetch(u,{signal:AbortSignal.timeout(120000)});if(!r.ok) throw Error(r.status);window.clipData=await r.blob();return clipData.size}""",u)
    if not size: raise InvalidMedia('未找到可下载的视频流')
    tmp=dest.with_suffix('.partial.mp4')
    try:
        with tmp.open('wb') as f:
            for i in range(0,size,1024*1024):
                chunk=tab.evaluate("""i=>new Promise((ok,fail)=>{let f=new FileReader();f.onload=()=>ok(f.result.split(',')[1]);f.onerror=fail;f.readAsDataURL(clipData.slice(i,i+1048576))})""",i)
                f.write(base64.b64decode(chunk))
                if progress: progress('写入视频',f.tell(),size)
        verify(tmp,0)
        tmp.rename(dest)
    finally: tmp.unlink(missing_ok=True)
    return dict(title=title,views=None,likes=None,date=None,status='已保存',detail=verify(dest,0))

def tiktok(ctx,url,save,progress=None):
    tab=ctx.new_page()
    media=[]
    def track(r):
        try:
            host=urlsplit(r.url).hostname or ''
            if not host.endswith(('.tiktok.com','.tiktokcdn.com','.tiktokv.com')) or r.status not in (200,206): return
            if not (r.headers.get('content-type') or '').lower().startswith('video/'): return
            total=int(r.headers.get('content-length') or 0)
            m=re.search(r'/(\d+)\s*$',r.headers.get('content-range') or '')
            if m: total=int(m.group(1))
            if total: media.append((total,r.url))
        except Exception: pass
    tab.on('response',track)
    try:
        response=tab.goto(url,wait_until='domcontentloaded',timeout=30000)
        check_limit(tab,response)
        try:
            info=tab.evaluate("""()=>JSON.parse(document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__').textContent).__DEFAULT_SCOPE__['webapp.video-detail'].itemInfo.itemStruct""")
        except Exception:
            info=None
        if not info: return _tiktok_stream(tab,url,save,media,progress)
        vid=info['id']
        if not vid.isdigit() or ('/video/' in url and not url.endswith('/'+vid)): raise ValueError()
        stats=info['stats']
        result=dict(title=info.get('desc','')[:90] or '@'+info['author']['uniqueId'],views=stats.get('playCount'),likes=stats.get('diggCount'),date=datetime.datetime.fromtimestamp(int(info['createTime'])).strftime('%Y%m%d'),status='已读取')
        if save:
            dest=app.OUT/f'TikTok_{vid}.mp4'
            video=info['video']
            if not dest.exists():
                sizes={int(x['PlayAddr'].get('DataSize') or 0) for x in video.get('bitrateInfo',[]) if x.get('PlayAddr')}
                sizes.add(int(video.get('size') or 0))
                sizes.discard(0)
                source=None
                for _ in range(24):
                    source=next(((n,u) for n,u in media if n in sizes),None)
                    if source: break
                    tab.wait_for_timeout(500)
                if source:
                    n,u=source
                else:
                    # 下载按钮被关闭或码率列表缺失时，直接使用浏览器的播放地址/已捕获媒体流
                    n=0
                    u=video.get('playAddr') or ''
                    if not u.startswith('http'):
                        u=next((x for _,x in sorted(media,reverse=True) if x.startswith('http')),'')
                    if not u.startswith('http'):
                        try:
                            u=tab.evaluate("()=>{const v=document.querySelector('video');return v?(v.currentSrc||v.src||''):''}") or ''
                        except Exception: u=''
                    if not u.startswith('http'): raise InvalidMedia('未找到可下载的视频流')
                size=tab.evaluate("""async u=>{let r=await fetch(u,{signal:AbortSignal.timeout(90000)});if(!r.ok) throw Error(r.status);window.clipData=await r.blob();return clipData.size}""",u)
                if not size or (n and abs(size-n)>1024): raise InvalidMedia('文件大小不符')
                tmp=dest.with_suffix('.partial.mp4')
                try:
                    with tmp.open('wb') as f:
                        for i in range(0,size,1024*1024):
                            chunk=tab.evaluate("""i=>new Promise((ok,fail)=>{let f=new FileReader();f.onload=()=>ok(f.result.split(',')[1]);f.onerror=fail;f.readAsDataURL(clipData.slice(i,i+1048576))})""",i)
                            f.write(base64.b64decode(chunk))
                            if progress: progress('写入视频',f.tell(),size)
                    verify(tmp,video.get('duration'))
                    tmp.rename(dest)
                finally: tmp.unlink(missing_ok=True)
            result['detail']=verify(dest,video.get('duration'))
            result['status']='已保存'
        return result
    finally: tab.close()

def search(ctx,site,word):
    tab=ctx.new_page()
    try:
        url=app.search_url(site,word)
        response=tab.goto(url,wait_until='domcontentloaded',timeout=30000)
        found={}
        blocked=False
        rounds=26 if site=='tk' else 16
        for i in range(rounds):
            tab.wait_for_timeout(900)
            check_limit(tab,response)
            for raw,title in app.collect(tab):
                key=app.canonical(raw)
                if key and (site=='tk')==('tiktok.com/' in key):
                    found[key]=title
            if site=='tk' and not found:
                try: body=tab.locator('body').inner_text(timeout=800).lower()
                except Exception: body=''
                if any(x in body for x in ('drag the puzzle piece','拖拽拼图','拖动拼图','完成验证','verify to continue','captcha','请完成下列验证')):
                    blocked=True
                    break
            if found:
                if len(found)>=24 or i>=10: break
                tab.mouse.wheel(0,850)
            elif site=='tk' and i in (4,8,12,16,20):
                try: tab.mouse.wheel(0,850)
                except Exception: pass
        if not found:
            if blocked:
                emit(msg='TikTok 要求完成拼图验证，自动化搜索被平台拦截；登录状态本身已导入。请在普通 Chrome 中搜索关键词，复制视频链接后点「导入剪贴板链接」。')
            else:
                emit(msg='没有结果。可直接导入链接。若平台提示访问频繁，请暂停操作。')
            return
        for u,t in list(found.items())[:30]: emit(url=u,title=t or u,status='待分析')
        emit(msg='找到 %d 条链接，已自动去重。勾选后点击「分析数据」。'%min(30,len(found)))
    finally: tab.close()

# ---------- 浏览器媒体流捕获（可播放即可保存） ----------

def _strip_range(u):
    sp=urlsplit(u)
    if 'bytestart=' not in sp.query and 'byteend=' not in sp.query: return u
    q='&'.join(p for p in sp.query.split('&') if p and not p.startswith(('bytestart=','byteend=')))
    return urlunsplit((sp.scheme,sp.netloc,sp.path,q,sp.fragment))

def _probe(path):
    try:
        out=subprocess.run(['ffprobe','-v','error','-show_entries','stream=codec_type,codec_name,width,height,bit_rate:format=duration,size,bit_rate','-of','json',str(path)],capture_output=True,timeout=40)
        if out.returncode!=0: return None
        meta=json.loads(out.stdout.decode('utf-8','replace'))
        streams=meta.get('streams') or []
        v=next((s for s in streams if s.get('codec_type')=='video' and int(s.get('width') or 0)>0),None)
        a=next((s for s in streams if s.get('codec_type')=='audio'),None)
        fmt=meta.get('format') or {}
        return dict(v=v,a=a,dur=float(fmt.get('duration') or 0),size=int(fmt.get('size') or 0),bitrate=int(fmt.get('bit_rate') or 0))
    except Exception:
        return None

def _http_download(url,headers,path,progress=None):
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req,timeout=60) as r:
        total=int(r.headers.get('Content-Length') or 0)
        done=0
        with open(path,'wb') as f:
            while True:
                chunk=r.read(512*1024)
                if not chunk: break
                f.write(chunk); done+=len(chunk)
                if progress: progress('写入视频',done,total)
    return done

def ig_capture(ctx,url,save,progress=None):
    """Instagram 回退：捕获页面实际播放的 DASH 视频轨/音频轨，必要时 FFmpeg 合并。"""
    m=re.search(r'/(?:reel|reels|p|tv)/([\w-]+)',url)
    short=m.group(1) if m else str(int(time.time()))
    tab=ctx.new_page()
    hits={}
    def track(r):
        try:
            ct=(r.headers.get('content-type') or '').lower()
            u=r.url
            if not u.startswith('http') or not (ct.startswith('video/') or ct.startswith('audio/')): return
            host=urlsplit(u).hostname or ''
            if not any(h in host for h in ('cdninstagram.com','fbcdn.net','instagram.com')): return
            base=_strip_range(u)
            est=int(r.headers.get('content-length') or 0)
            mm=re.search(r'/(\d+)\s*$',r.headers.get('content-range') or '')
            if mm: est=int(mm.group(1))
            me=re.search(r'[?&]byteend=(\d+)',u)
            if me: est=max(est,int(me.group(1))+1)
            old=hits.get(base)
            if old is None or est>old['est']:
                hits[base]=dict(url=base,est=est,first=u)
        except Exception:
            pass
    tab.on('response',track)
    tmp=None
    try:
        try:
            tab.goto(url,wait_until='domcontentloaded',timeout=45000)
        except Exception:
            pass
        start=time.time(); dom=''; domdur=0
        while time.time()-start<16:
            tab.wait_for_timeout(500)
            try:
                info=tab.evaluate("()=>{const v=document.querySelector('video');return v?{src:v.currentSrc||v.src||'',dur:(isFinite(v.duration)?v.duration:0),ready:v.readyState}:null}")
            except Exception:
                info=None
            if info:
                dom=info.get('src') or ''; domdur=float(info.get('dur') or 0)
            elapsed=time.time()-start
            if hits and elapsed>4 and info and info.get('ready',0)>=1: break
            if len(hits)>=6 and elapsed>7: break
        if dom.startswith('http'):
            base=_strip_range(dom)
            hits.setdefault(base,dict(url=base,est=0,first=dom))
        try: title=(tab.locator('meta[property="og:title"]').first.get_attribute('content') or '').strip()
        except Exception: title=''
        if not title:
            try: title=tab.title()
            except Exception: title=''
        title=re.sub(r'\s+',' ',title or '').strip()[:95] or f'Instagram {short}'
        if not hits:
            raise RuntimeError('未能捕获视频流，请确认页面可正常播放或先登录')
        if not save:
            return dict(title=title,views=None,likes=None,date=None,status='已读取')
        if progress: progress('捕获视频流',0,None)
        cands=sorted(hits.values(),key=lambda h:h['est'],reverse=True)[:8]
        ua='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
        try: ua=tab.evaluate('navigator.userAgent') or ua
        except Exception: pass
        headers={'Referer':url,'User-Agent':ua,'Accept':'video/*,audio/*,*/*;q=0.8','Accept-Encoding':'identity','Range':'bytes=0-'}
        cookie='; '.join(f"{c['name']}={c['value']}" for c in ctx.cookies([url]) if 'instagram.com' in (c.get('domain') or ''))
        if cookie: headers['Cookie']=cookie
        tmp=app.OUT/f'_capture_{short}_{int(time.time()*1000)}'
        tmp.mkdir(parents=True,exist_ok=True)
        tracks=[]
        for i,h in enumerate(cands):
            path=tmp/f'track_{i}.mp4'
            try:
                got=_http_download(h['url'],headers,path)
                if got<1024: continue
                info=_probe(path)
                if info and (info['v'] or info['a']):
                    info.update(path=path,est=h['est'])
                    tracks.append(info)
            except Exception as e:
                print('track fetch failed',type(e).__name__,str(e)[:120],file=sys.stderr)
                continue
        if not tracks: raise RuntimeError('媒体流下载失败')
        vids=[t for t in tracks if t['v']]
        auds=[t for t in tracks if t['a'] and not t['v']]
        if not vids: raise RuntimeError('未获得视频轨')
        def vscore(t):
            v=t['v']
            near=1 if domdur>0 and abs(t['dur']-domdur)<=1.0 else 0
            return (near,int(v.get('width') or 0)*int(v.get('height') or 0),int(v.get('bit_rate') or 0) or t['bitrate'],t['size'])
        best_v=max(vids,key=vscore)
        best_a=None
        if auds:
            best_a=max(auds,key=lambda t:(1 if abs(t['dur']-best_v['dur'])<=1.0 else 0,int(t['a'].get('bit_rate') or 0) or t['bitrate'],t['size']))
        if best_v['a'] or not best_a:
            final=app.OUT/f'Instagram_{short}.mp4'
            shutil.copyfile(best_v['path'],final)
            audio_ok=bool(best_v['a'])
        else:
            out=tmp/'merged.mp4'
            subprocess.run(['ffmpeg','-y','-v','error','-i',str(best_v['path']),'-i',str(best_a['path']),'-c','copy','-movflags','+faststart',str(out)],capture_output=True,timeout=300)
            final=app.OUT/f'Instagram_{short}.mp4'
            if not out.is_file():
                out=tmp/'merged.mkv'
                subprocess.run(['ffmpeg','-y','-v','error','-i',str(best_v['path']),'-i',str(best_a['path']),'-c','copy',str(out)],capture_output=True,timeout=300)
                final=app.OUT/f'Instagram_{short}.mkv'
                if not out.is_file(): raise RuntimeError('音视频合并失败')
            shutil.copyfile(out,final)
            audio_ok=True
        return dict(title=title,views=None,likes=None,date=None,status='已保存',filepath=str(final),duration=best_v['dur'] or domdur or 0,audio=audio_ok)
    finally:
        try: tab.close()
        except Exception: pass
        if tmp is not None:
            shutil.rmtree(tmp,ignore_errors=True)

def instagram(ctx,url,save,progress=None):
    try:
        with contextlib.redirect_stdout(sys.stderr):
            data=app.process_post(url,save,ctx.cookies([url]),progress)
        if not save: return data
        files=data.pop('files',None)
        if files is None: files=[data.pop('filepath')]
        duration=data.pop('duration',None); audio=bool(data.pop('audio',False))
        good=0; details=[]; first_detail=''
        for fp in files:
            if not fp or not Path(fp).is_file(): continue
            try:
                d=verify(fp,duration if len(files)==1 else 0,audio if len(files)==1 else False)
            except InvalidMedia:
                continue
            good+=1; details.append(d); first_detail=first_detail or d
        if not good: raise InvalidMedia('解析结果中没有有效视频')
        data['detail']=details[0] if good==1 else f'{first_detail} · 共 {good} 个视频'
        return data
    except Exception as err:
        print('yt-dlp fallback:',type(err).__name__,str(err)[:200],file=sys.stderr)
        data=ig_capture(ctx,url,save,progress)
        if save:
            data['detail']=verify(data.pop('filepath'),data.pop('duration',0),data.pop('audio',False))
        return data

def run(p):
    contexts={}
    root=app.ROOT/'checks' if '--check' in sys.argv else app.ROOT
    def profile(key):
        return str(root/('WorkProfileInstagram' if key=='ig' else 'WorkProfileTikTok'))
    def state_dir(key):
        return Path(root)/'auth'/('instagram' if key=='ig' else 'tiktok')
    def statefile(key):
        return str(state_dir(key)/'session_state.json')
    def login_log(msg):
        try:
            with open(root/'login-diagnostic.log','a',encoding='utf-8') as f:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ')+msg+'\n')
        except Exception: pass
    def state_candidates(key):
        base=state_dir(key)
        return [base/'session_state.json',base/'session_state.tmp.json',base/'session_state_backup.json']
    def init_auth():
        # 登录凭据独立于浏览器工作目录保存；工作目录损坏/被占用时不影响已导入的登录态
        for key,legacy in (('tk',root/'Profile'/'session_state.json'),('ig',root/'InstagramProfile'/'session_state.json')):
            try: state_dir(key).mkdir(parents=True,exist_ok=True)
            except Exception: pass
            main=state_dir(key)/'session_state.json'
            if not main.exists() and legacy.is_file():
                try: shutil.copy2(legacy,main)
                except Exception as e: print('auth migrate failed',type(e).__name__,str(e)[:120],file=sys.stderr)
    init_auth()
    def persist(ctx,key):
        """原子保存登录态；主文件被占用或只读时改存备份，绝不影响已打开的登录窗口。"""
        main=Path(statefile(key))
        tmp=main.with_name('session_state.tmp.json')
        first_err=''
        try:
            ctx.storage_state(path=str(tmp))
            os.replace(tmp,main)
            return True
        except Exception:
            first_err=traceback.format_exc()
        try:
            ctx.storage_state(path=str(main.with_name('session_state_backup.json')))
            if 'closed' not in first_err.lower(): login_log('storage_state fallback used\n'+first_err)
            return True
        except Exception:
            if 'closed' not in first_err.lower():
                login_log('storage_state failed\n'+first_err+'\n'+traceback.format_exc())
            return False
    def context(key):
        if key not in contexts:
            ctx=None; last_err=None
            for attempt in range(3):
                pdir=profile(key) if attempt==0 else profile(key)+f'_{int(time.time()*1000)}_{attempt}'
                try:
                    ctx=p.chromium.launch_persistent_context(pdir,channel='chrome',headless=True)
                    break
                except Exception as e:
                    last_err=e
                    print('profile launch failed',pdir,type(e).__name__,str(e)[:120],file=sys.stderr)
                    time.sleep(0.6)
            if ctx is None: raise last_err
            candidates=[p for p in state_candidates(key) if p.is_file()]
            candidates.sort(key=lambda p:p.stat().st_mtime,reverse=True)
            for st in candidates:
                try:
                    saved=json.loads(st.read_text(encoding='utf-8'))
                    cookies=[]
                    for c in saved.get('cookies',[]):
                        if not c.get('name') or not c.get('domain'): continue
                        cc={k:c[k] for k in ('name','value','domain','path','expires','httpOnly','secure','sameSite') if k in c}
                        if cc.get('sameSite') not in ('Strict','Lax','None'): cc.pop('sameSite',None)
                        cookies.append(cc)
                    # launch_persistent_context 不接受 storage_state，改为启动后注入保存的 Cookie（含会话级 Cookie）
                    for cc in cookies:
                        try: ctx.add_cookies([cc])
                        except Exception: pass
                    break
                except Exception as e:
                    print('restore state failed',type(e).__name__,str(e)[:150],file=sys.stderr)
            contexts[key]=ctx
        return contexts[key]
    for line in sys.stdin:
        try:
            q=json.loads(line.lstrip('\ufeff'))
            op=q['op']
            site=q.get('site')
            if op=='story':
                import story
                story.handle(q,emit)
                q.clear()
                line=''
                continue
            if op=='import':
                links=list(dict.fromkeys(filter(None,map(app.canonical,re.findall(r'https://[a-zA-Z0-9._/@-]+',q['text'])))))
                for u in links: emit(url=u,title=u,status='待分析')
                emit(msg=f'识别到 {len(links)} 条视频链接，已自动去重。')
                continue
            if op=='login':
                if site not in ('tk','ig'): site='ig'
                try:
                    if site in contexts: contexts.pop(site).close()
                except Exception:
                    login_log('close hidden context failed\n'+traceback.format_exc())
                try:
                    # 以真正的普通 Chrome 打开独立的登录配置（无 Playwright/自动化/CDP 标志），
                    # 用户正常登录并关闭窗口后，再由 Chrome 自身解密的 Cookie 导入到程序工作配置。
                    exe=None
                    for cand in (
                        Path(os.environ.get('PROGRAMFILES','C:\\Program Files'))/'Google/Chrome/Application/chrome.exe',
                        Path(os.environ.get('PROGRAMFILES(X86)','C:\\Program Files (x86)'))/'Google/Chrome/Application/chrome.exe',
                        Path(os.environ.get('LOCALAPPDATA',''))/'Google/Chrome/Application/chrome.exe'):
                        if cand.is_file(): exe=str(cand); break
                    if not exe: raise RuntimeError('未找到 Google Chrome 浏览器')
                    plain=Path(root)/'ChromeLoginProfile'/('TikTok' if site=='tk' else 'Instagram')
                    plain.mkdir(parents=True,exist_ok=True)
                    login_url='https://www.tiktok.com/login' if site=='tk' else 'https://www.instagram.com/'
                    emit(msg='正在打开普通 Chrome 登录窗口，请稍候…')
                    proc=subprocess.Popen([exe,f'--user-data-dir={plain}','--no-first-run','--no-default-browser-check','--disable-background-mode',login_url],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    emit(msg='已打开普通 Chrome（非自动化窗口）。登录成功后请直接关闭整个窗口，程序会自动导入 Cookie。')
                    proc.wait()
                    time.sleep(0.8)
                    # 用同一目录读取 Cookie；Chrome 会用自己的密钥解密。只保留当前平台的 Cookie。
                    imp=p.chromium.launch_persistent_context(str(plain),channel='chrome',headless=True,ignore_default_args=['--password-store=basic','--use-mock-keychain'])
                    try:
                        allck=imp.cookies()
                        if site=='tk':
                            cookies=[c for c in allck if 'tiktok' in (c.get('domain') or '').lower()]
                        else:
                            cookies=[c for c in allck if 'instagram.com' in (c.get('domain') or '').lower()]
                    finally:
                        try: imp.close()
                        except Exception: pass
                    if not cookies:
                        emit(msg='普通 Chrome 窗口已关闭，但没有读取到该平台的 Cookie。请确认登录后关闭整个窗口再试。')
                        continue
                    state={'cookies':cookies,'origins':[]}
                    main=Path(statefile(site)); tmp_state=main.with_name('session_state.tmp.json')
                    tmp_state.write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8')
                    try:
                        os.replace(tmp_state,main)
                    except Exception:
                        main.with_name('session_state_backup.json').write_text(json.dumps(state,ensure_ascii=False),encoding='utf-8')
                        login_log('imported state saved to backup\n'+traceback.format_exc())
                    names={c.get('name','') for c in cookies}
                    logged=any(n in names for n in ('sessionid','sessionid_ss','sid_tt','sid_guard'))
                    if logged:
                        emit(msg=f'已导入 {len(cookies)} 个 Cookie，登录状态已就绪，可以开始搜索或下载。')
                    else:
                        emit(msg=f'已导入 {len(cookies)} 个游客 Cookie，但未检测到登录会话。请确认普通 Chrome 中已登录成功；若仍提示访问频繁，请等待一段时间再试。')
                except Exception as err:
                    print('plain chrome login failed',type(err).__name__,str(err)[:200],file=sys.stderr)
                    login_log('plain chrome login failed\n'+traceback.format_exc())
                    emit(msg='普通 Chrome 登录或导入失败：'+str(err)[:90])
                continue
            if op=='search':
                search(context(site),site,q['text'])
                continue
            if op not in ('read','save'): continue
            urls=q['urls']
            failures=0
            limited=set()
            last_detail=''
            for i,url in enumerate(urls):
                if app.canonical(url)!=url: continue
                key='tk' if 'tiktok.com/' in url else 'ig'
                if key in limited:
                    failures+=1
                    emit(url=url,status='访问频繁 · 已跳过')
                    continue
                save=op=='save'
                def progress(label,done,total):
                    amount=f' {min(100,done*100/total):.0f}%' if total else ''
                    if done: amount+=f'  {done/1048576:.1f} MB'
                    emit(msg=f'{i+1}/{len(urls)}  {label}{amount}')
                emit(url=url,status='下载中…' if save else '分析中…',msg=f'正在处理 {i+1} / {len(urls)}')
                try:
                    ctx=context(key)
                    if key=='tk':
                        try:
                            data=tiktok(ctx,url,save,progress)
                        except Limited:
                            raise
                        except Exception as first:
                            if re.search(r'\b429\b|captcha|拼图|verify to continue|访问频繁',str(first),re.I):
                                raise Limited() from first
                            print('tiktok capture fallback:',type(first).__name__,str(first)[:200],file=sys.stderr)
                            with contextlib.redirect_stdout(sys.stderr):
                                data=app.process(url,save,ctx.cookies([url]),progress)
                            if save:
                                data['detail']=verify(data.pop('filepath'),data.pop('duration'),data.pop('audio'))
                    else:
                        data=instagram(ctx,url,save,progress)
                    if save:
                        last_detail=data.pop('detail')
                        data['status']='已保存 · '+last_detail.split(' · ')[0]
                    emit(url=url,**data)
                except Exception as err:
                    failures+=1
                    print(type(err).__name__,str(err)[:300],file=sys.stderr)
                    if isinstance(err,Limited) or '429' in str(err):
                        limited.add(key)
                        emit(url=url,status='访问频繁 · 已暂停')
                    else: emit(url=url,status=failure(err))
                if i+1<len(urls):time.sleep(1)
            emit(msg=f'处理完成，共 {len(urls)} 条，未完成 {failures} 条。'+('已跳过受限平台的剩余任务，请稍后再试。' if limited else ('最后保存  '+last_detail if last_detail else '')))
        except Limited:
            emit(msg='平台提示访问频繁，搜索已停止。请稍后再试。')
        except Exception as err:
            print(type(err).__name__,str(err)[:300],file=sys.stderr)
            emit(msg='操作失败，请检查网络、关键词和 Chrome，并关闭其他Yuzuha-crawl窗口后重试。')
        finally:
            for k,c in list(contexts.items()):
                persist(c,k)
            emit(done=True)
    for ctx in contexts.values(): ctx.close()

if __name__=='__main__':
    if '--check' in sys.argv: app.OUT=app.ROOT/'checks'/'desktop';app.OUT.mkdir(parents=True,exist_ok=True)
    with app.sync_playwright() as p: run(p)

