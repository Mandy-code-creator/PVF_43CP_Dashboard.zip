# -*- coding: utf-8 -*-
"""43CP PVF dashboard. Run: streamlit run app.py. No external AI or data upload service."""
import re, io, unicodedata, hashlib, json, datetime as dt
import numpy as np
import pandas as pd

APP_VERSION='V23.0'
REMARK='產線備註說明'; DATE='生產日期'; MIN='停機時間(分)'
NORMAL='一般訂單'; MULTI='多PASS訂單'; UNKNOWN='未確認'
A='改善前'; B='改善後'; C='全面改善後'
REQUIRED=['線別',DATE,MIN,REMARK]
CN={'一':1,'二':2,'兩':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10}
NUM=r'[一二兩三四五六七八九十]|\d{1,2}'
ORD=re.compile(rf'第\s*({NUM})\s*次|(?<![A-Z0-9])試(?:塗)?\s*([1-9]\d?)\s*(?=[:：(（\s])',re.I)
ORDER=re.compile(r'訂單\s*(?:[（(][^()（）\n]{0,50}[)）])?\s*[:：]?\s*([A-Z][0-9][A-Z0-9]{6,13})\b',re.I)
PAINT=re.compile(r'((?:PN[A-Z0-9]{7}|TSB[A-Z0-9]{6}))(?![A-Z0-9])',re.I)
PRIMER=re.compile(r'(?<!背)(?:正面底漆|正底漆|面底漆|面底|正底|(?<![背面])底漆)\s*[:：]?\s*([A-Z]{2,5}[A-Z0-9]{4,9}|\d[A-Z0-9]{3})\b',re.I)
CONT=re.compile(r'承上頁|承上[一前]班|接續上[一前]班|承接上[一前]班|續上頁|承前頁')
APPROVAL=re.compile(r'(?:客戶|營業|烤品|品保|工程師|課長|技術部|蘇工|簡工|陳課|吳工).{0,55}(?:同意|允許|指示|確認).{0,15}(?:投產|生產)|同意(?:可|直接|先行|先)?(?:投產|生產)|暫留待判',re.I)
DEVIATION=re.compile(r'不符|不足|過高|過低|超過|超規|異常|不佳|髮絲|污染|NG|偏高|偏低|疑慮',re.I)
REASONS={'膜厚異常':r'膜厚.{0,10}(?:不足|過低|過高|超過|超標|不符|偏低|偏高)|(?:不足|過低|過高).{0,4}膜厚','色差異常':r'色差.{0,12}(?:過大|不符|超規|異常|NG)|偏色','光澤異常':r'光澤.{0,10}(?:不足|過高|過低|超過|不符|異常|NG)','黏度異常':r'黏度.{0,8}(?:過高|過低|異常|不足)|流動性不佳','表面品質異常':r'表面.{0,10}(?:不佳|不良|NG|異常)|髮絲|顆粒|氣泡|火山孔|游痕|龜裂|輥痕|壓痕|塗抹不均|塗膜不均','物性異常':r'MEK.{0,18}(?:NG|見底漆|脫漆)|鉛筆硬度.{0,15}NG|物性.{0,5}NG','塗料異常':r'油漆異常|塗料異常|不相容','設備/製程異常':r'輥輪.{0,8}(?:異常|損傷)|電腦色差板異常|漆盤.{0,12}溢出|設備異常'}

def norm(x):
    return '' if pd.isna(x) else unicodedata.normalize('NFKC',str(x)).replace('\x7f','').replace('\x00','').strip()

def number(x):
    return CN.get(x, int(x) if x and x.isdigit() else 0)

def minutes(x):
    v=pd.to_numeric(x,errors='coerce'); return float(v) if pd.notna(v) and np.isfinite(v) and v>=0 else np.nan

def clock(x):
    if isinstance(x,(dt.time,dt.datetime)): return x.hour*60+x.minute
    if isinstance(x,(float,np.floating)) and 0<=x<1: return round(x*1440)
    s=norm(x); m=re.fullmatch(r'(\d{1,2}):(\d{2})(?::\d{2})?',s)
    if m: h,mi=map(int,m.groups())
    else:
        s=re.sub(r'\.0$','',s)
        if not re.fullmatch(r'\d{1,4}',s): return None
        h,mi=divmod(int(s),100)
    return h*60+mi if 0<=h<24 and 0<=mi<60 else None

def parse_date(x):
    if isinstance(x,(int,float,np.integer,np.floating)) and pd.notna(x) and 20000<x<80000: return pd.to_datetime(x,unit='D',origin='1899-12-30').normalize()
    v=pd.to_datetime(x,errors='coerce'); return v.normalize() if pd.notna(v) else pd.NaT

def pass_info(t):
    # Only the trial header indicates the current PASS; references in body are not current PASS.
    h=re.search(r'試塗\s*(?:訂單)?\s*\(([^)]{1,100})\)',t,re.I)
    header=h.group(1) if h else ''
    converted=bool(re.search(r'(?:改為|改成|改回|修改為)\s*(?:1\s*/\s*1\s*PASS|單\s*PASS|1\s*PASS)',t,re.I))
    frac=re.search(r'(\d+)\s*/\s*(\d+)\s*PASS',header,re.I)
    m=re.search(r'第\s*('+NUM+r')\s*PASS',header,re.I)
    if converted: return '',True,'PASS方式變更，需確認實際工序'
    if frac:
        p,total=map(int,frac.groups()); return (str(p) if total>1 else ''),total>1,'' if total>1 else '明示單PASS'
    if m: return str(number(m.group(1))),True,''
    if re.search(r'[2-9]\s*PASS|多\s*PASS',header,re.I): return '',True,'PASS序號未明'
    return '',False,''

def paint_codes(t):
    # PN B P codes can be primer; never infer front primer from back primer or thickness.
    p=PRIMER.search(t); primer=p.group(1).upper() if p else ''
    tops=[]
    for m in PAINT.finditer(t):
        code=m.group(1).upper()
        if code.startswith('PNBP'):
            if not primer: primer=code
        elif not re.search(r'背(?:面)?(?:底漆|底|漆|面漆)?\s*[:：]?\s*$',t[max(0,m.start()-12):m.start()]) and code not in tops: tops.append(code)
    if not primer:
        m=re.search(r'(?:^|[\s/])(?:面底漆|正底漆|底漆)\s*[:：]?\s*(\d[A-Z0-9]{3})(?![A-Z0-9])',t,re.I)
        if m: primer=m.group(1).upper()
    return primer,' / '.join(tops)

# A length-qualified trial is an actual observation, not a PASS or a numbered instruction.
TRIAL_LENGTH=re.compile(r'\s*試(?:塗|製)\s*(?:約\s*)?\d+(?:\.\d+)?\s*(?:公尺|米|M(?![A-Z]))',re.I)
RESULT_PREFIX=re.compile(r'\s*(?:試塗(?:最終)?結果|試塗\s*[:(\[]|[:(\[]|(?:NG|OK)(?![A-Z]))',re.I)
RESULT_TOKEN=re.compile(r'\s*(?:試塗(?:最終)?結果\s*)?[:(\[ /]*\s*(?:試塗(?:最終)?結果\s*[: /]*)?\s*(OK|NG)(?![A-Z])',re.I)

def markers(t):
    out=[]; matches=list(ORD.finditer(t))
    for i,m in enumerate(matches):
        n=number(m.group(1) or m.group(2))
        tail=t[m.end():matches[i+1].start() if i+1<len(matches) else len(t)]
        length=TRIAL_LENGTH.match(tail)
        if not (length or RESULT_PREFIX.match(tail)): continue
        # Do not read a prospective or production instruction as an observed trial.
        if re.search(r'(?:準備|預計|預定|安排|待|將|擬|再進行)\s*$',t[max(0,m.start()-12):m.start()]): continue
        if length:
            # E.g. 第二次試塗20米\n(試塗結果OK), or 第三次試塗50米,並將...\n(試塗結果OK).
            # Only look at the immediate clause or following result line, never later trials.
            remainder=tail[length.end():]
            head=re.split(r'\n',remainder,1)[0][:160]
            next_line=re.match(r'[^\n]{0,180}\n\s*(?=\(?\s*試塗結果)',remainder)
            status=RESULT_TOKEN.match(head) or (RESULT_TOKEN.match(remainder[next_line.end():]) if next_line else None)
        else:
            head=re.split(r'[\n\r]',tail,1)[0][:160]
            status=RESULT_TOKEN.match(head)
        result=status.group(1).upper() if status else ''
        if not result:
            par=re.match(r'\s*\(([^)]{1,65})\)',head)
            if par and not re.search(r'再試|若NG|若OK',par.group(1),re.I):
                statuses=re.findall(r'(?<![A-Z])(OK|NG)(?![A-Z])',par.group(1),re.I)
                if len(set(x.upper() for x in statuses))==1: result=statuses[0].upper()
        out.append((n,result,m.start()))
    return out

def generic_result(t):
    ms=list(re.finditer(r'(?:最終試塗結果|試塗最終結果|試塗結果)\s*[:：/ ]*\s*(OK|NG)(?![A-Z])',t,re.I))
    final=''; plain=''
    for m in ms:
        prefix=t[max(0,m.start()-12):m.start()]
        if re.search(r'(?:第\s*(?:'+NUM+r')\s*次|試(?:塗)?\s*\d+)\s*[:( ]*$',prefix): continue
        # A length-qualified ordinal's own result is not an event-level summary.
        prior=[o for o in ORD.finditer(t,0,m.start())]
        if prior:
            between=t[prior[-1].end():m.start()]; length=TRIAL_LENGTH.match(between)
            if length and len(between)<=200 and between.count('\n')<=1 and not re.search(r'膜厚\s*[:=]?\s*\d|(?<![A-Z])E\s*[:=]',between,re.I): continue
        if '最終' in m.group(0): final=m.group(1).upper()
        else: plain=m.group(1).upper()
    return final,plain


def single_measurement_set(t):
    """One measurement set, including explicitly documented front/back measurements."""
    if not re.search(r'(?:色差\s*)?E\s*[:=]|膜厚\s*[:]?\s*\d|光澤\s*[:]?\s*\d',t,re.I): return False
    e_count=len(re.findall(r'(?<![A-Z])E\s*[:=]',t,re.I))
    if e_count<=1: return True
    if e_count!=2: return False
    front=bool(re.search(r'正面(?:漆)?(?:總)?膜厚|正面\s*E\s*[:=]',t,re.I))
    back=bool(re.search(r'背(?:面|底漆)(?:總)?膜厚|背面\s*E\s*[:=]',t,re.I))
    return front and back

# Production decisions are distinct from quality results. Do not treat earlier trial NG
# as a final rejection; only use explicit closure or a final production decision.
PRODUCTION_ORD=re.compile(rf'(?:以|依|採用)\s*第\s*({NUM})\s*次\s*(?:試塗)?\s*(?:之|的)?條件\s*(?:正式|正常)?(?:投產|生產)',re.I)
PRODUCTION_OK=re.compile(r'確認後(?:可|即|正常)?(?:投產|生產)|(?:指示|決定|通知)(?:以[^\n。；]{0,30}條件)?\s*(?:正常|正式|直接|繼續)?(?:投產|生產)|(?:試塗|試製)(?:合格|OK)[，,。； ]*(?:可|開始|正式)?(?:投產|生產)',re.I)
RETURN=re.compile(r'暫時退料|退料暫|退料[。.,， ]*(?:$|擇日|結束|換色)|(?:決定|指示|通知|辦理|直接|油漆|塗料)(?:暫時)?退料|退料(?:不|暫不)投產|NG[，,/ ]*退料',re.I)
NO_PRODUCTION=re.compile(r'暫緩投產|暫不投產|不予投產|不投產|停止試塗|取消生產|不再試塗|試塗失敗',re.I)
SPECIAL_PRODUCTION=re.compile(r'(?:客戶|業主|客方|客人)[^\n。；]{0,35}(?:同意|允許|接受)[^\n。；]{0,16}(?:投產|生產)|特採|特別放行',re.I)


def outcome(ts, lasttext, obs, explicit, plain, hard_closed, pending):
    """Return final result, production disposition, evidence, selected trial and closure.
    Unknown observations remain unknown. An all-NG inference requires a closed event.
    """
    # Ignore prior-return dates in trial headers (e.g. PVF/6月24日NG退).
    current=re.sub(r'試塗\s*\([^)]*\)', '', lasttext, flags=re.I)
    nmax=max(obs,default=0)
    picked=list(PRODUCTION_ORD.finditer(ts)); chosen=number(picked[-1].group(1)) if picked else 0
    # Generic result is an event summary; explicit final takes precedence.
    summary=explicit or plain
    production=bool(picked or PRODUCTION_OK.search(current))
    special=bool(SPECIAL_PRODUCTION.search(current))
    # Do not interpret '不退料/無需退料' or a conditional return as an actual return.
    return_text=re.sub(r'(?:不需|無需|不用|不|未|若|如需|必要時)(?:暫時)?退料', '', current)
    returned=bool(RETURN.search(return_text)); stopped=bool(NO_PRODUCTION.search(current))
    last=obs.get(nmax,{}).get('res','')
    all_ng=bool(nmax and all(obs.get(i,{}).get('res')=='NG' for i in range(1,nmax+1)))
    # Explicit contrary decisions require review, not silent promotion to OK.
    if (returned or stopped) and (summary=='OK' or production or special):
        return '',UNKNOWN,'生產/退料或最終結果矛盾，需核對',0,False
    if summary=='NG' and (production or special or last=='OK'):
        return '',UNKNOWN,'最終NG與生產指示/末次OK矛盾，需核對',0,False
    if returned: return 'NG','退料','備註明示退料',0,True
    if special: return '特採','特採投產','客戶同意或特採放行',chosen,True
    if summary=='OK': return 'OK','可投產','試塗結果明示OK'+(f'；採用第{chosen}次條件' if chosen else ''),chosen,True
    if production: return 'OK','可投產','依生產指示推定OK'+(f'；採用第{chosen}次條件' if chosen else ''),chosen,True
    if all_ng and not pending and (hard_closed or stopped or summary=='NG'):
        return 'NG','推定退料','各次皆NG且試塗已結束；依現場規則推定退料',0,True
    if summary=='NG' and not pending: return 'NG','不投產','試塗結果明示NG；退料未明示',0,True
    if stopped: return 'NG','不投產','備註明示停止或不投產',0,True
    if last=='OK' and not pending: return 'OK','可投產','末次試塗明示OK',nmax,True
    return '',UNKNOWN,'尚無足夠結束/投產證據',0,False

BATCH=re.compile(r'(?<![A-Z0-9])(?:N\d{3}[-－][A-Z0-9]{2,8}|[A-Z]\d{8,12})(?![A-Z0-9])',re.I)
STOP=re.compile(r'暫時退料|退料暫|退料[。.,， ]*(?:$|擇日)|暫緩投產|暫不投產|退料換色|退料結束|試塗結束|PVF製程結束|正式生產')
CHANGE=re.compile(r'換[一二三四五六七八九十\d]*料|換色|更換顏色|清洗漆盤|製程結束')
RETRY=re.compile(r'再試(?:塗|一次)|再試一次|重新試塗|再取板|重試')
BUCKETS=['1次','2次','3次','≥4次']

# Infer a single additional retry only when the latest numbered trial is NG,
# the same record describes a retry, and the current event has a final OK.
# An inferred count is not an independently measured trial result.
def infer_retry_count(lasttext, obs, final, terminal, chosen, flags):
    nmax=max(obs,default=0)
    if not nmax or not terminal or final!='OK' or obs[nmax].get('res')!='NG': return None
    if chosen or any('衝突' in f or '矛盾' in f for f in flags): return None
    last_marks=markers(lasttext)
    if not last_marks or last_marks[-1][0]!=nmax or last_marks[-1][1]!='NG': return None
    explicit,plain=generic_result(lasttext)
    if (explicit or plain)!='OK': return None
    tail=lasttext[last_marks[-1][2]:]
    # Do not interpret a planned/conditional trial, or an explicitly multiple retry, as one completed retry.
    if re.search(r'多次|數次|反覆|再試\s*(?:[2-9]|[二兩三四五六七八九十])\s*次|(?:預計|預定|擬|若|必要時|待[^，,。；\n]{0,35}後)\s*[^，,。；\n]{0,12}(?:再試|重試)',tail,re.I): return None
    retries=list(re.finditer(r'再試(?:塗(?:一次)?|一次)|重新試塗|重試一次',tail,re.I))
    if len(retries)!=1: return None
    return nmax+1



def batch_ids(t):
    # Only batch-like tokens in a labelled batch context (or standalone N-series batch).
    out=[]
    for m in BATCH.finditer(t):
        before=t[max(0,m.start()-36):m.start()]
        if m.group().upper().startswith('N') or re.search(r'批號|BATCH',before,re.I):
            out.append(m.group().upper().replace('－','-'))
    return list(dict.fromkeys(out))

def batch_pairs(t):
    # Pair with nearest preceding paint code, never broadcast backside batches to front paint.
    codes=list(PAINT.finditer(t)); out=[]
    for m in BATCH.finditer(t):
        b=m.group().upper().replace('－','-')
        if b not in batch_ids(t): continue
        prev=[c for c in codes if c.end()<=m.start() and m.start()-c.end()<95]
        if prev: out.append((b,prev[-1].group().upper()))
    return out

def route_mode(t,multi):
    if re.search(r'(?:改為|改成|改回|修改為)\s*(?:1\s*/\s*1\s*PASS|單\s*PASS|1\s*PASS)',t,re.I): return '單PASS','是'
    if re.search(r'單\s*PASS|1\s*/\s*1\s*PASS',t,re.I):
        return ('多/單PASS混合','是') if multi else ('單PASS','否')
    return ('多PASS' if multi else '一般'),'否'

def pvf_current_keyword(t):
    # Historical sample comparisons and future/next PVF process references
    # alone do not establish that the current trial is PVF.
    if re.search(r'試塗\s*(?:訂單)?\s*\([^)]*PVF|PVF\s*(?:試塗|試製)',t,re.I): return True
    cleaned=re.sub(r'(?:排程變更|改為|轉為|接續|接著|後續|下一單|下一訂單)\s*PVF\s*(?:製程|生產|訂單)?','',t,flags=re.I)
    cleaned=re.sub(r'PVF\s*(?:[\u4e00-\u9fff]{0,8}色(?:系)?(?:保留)?板|保留板|標準板|樣板|色板|製程結束|結束)', '',cleaned,flags=re.I)
    return bool(re.search(r'PVF',cleaned,re.I))

def scope(t):
    if re.search(r'試塗\s*\(\s*TEXTURE',t,re.I): return False
    return bool(re.search(r'PVF|PNB',t,re.I) and re.search(r'試塗|試覆塗',t))

def parse_source(df, source_sheet='Sheet1', selected_pvf=False):
    df=df.copy(); df.columns=[norm(c) for c in df.columns]
    missing=[x for x in REQUIRED if x not in df];
    if missing: raise ValueError('缺少欄位：'+', '.join(missing))
    df.insert(0,'原始列號',np.arange(len(df))+2); total=len(df)
    df=df[df['線別'].map(norm).str.upper().eq('43CP')].copy(); line_count=len(df)
    df[DATE]=df[DATE].map(parse_date); df[REMARK]=df[REMARK].map(norm); df[MIN]=df[MIN].map(minutes)
    for c in ['開始時間','結束時間','Source_File','停機代號','停機代號說明']:
        if c not in df: df[c]=''
    df['_clock']=df['開始時間'].map(clock); df['_end']=df['結束時間'].map(clock)
    dupcols=['線別',DATE,'開始時間','結束時間',MIN,'停機代號',REMARK]
    dup=df.duplicated(dupcols,keep='first'); duplicates=df.loc[dup,'原始列號'].tolist(); df=df.loc[~dup].copy()
    df=df.sort_values([DATE,'_clock','原始列號'],na_position='last',kind='stable')
    # Pass 1: build a global batch/code index before filtering remarks.
    batch_index={}; batch_evidence={}; records=df.to_dict('records')
    for r in records:
        t=r[REMARK]
        primer,top=paint_codes(t); front=set(top.split(' / '))|{primer}
        for batch,code in batch_pairs(t):
            batch_index.setdefault(batch,set()).add(code)
            if code.startswith('PNB') or (code in front and re.search(r'試塗\s*(?:訂單)?\s*\([^)]*PVF|PVF\s*試塗',t,re.I) and not re.search(r'PVF(?:結束|製程結束)|試塗\s*\(TEXTURE',t,re.I)):
                batch_evidence.setdefault((batch,code),[]).append(r['原始列號'])
    batch_map={b:next(iter(c)) for b,c in batch_index.items() if len(c)==1 and (b,next(iter(c))) in batch_evidence}
    events=[]; rows=[]; active=None; candidates=[]; identified={'PVF關鍵字':0,'PNB塗料代碼':0,'塗料批號比對':0,'關聯紀錄':0}
    for r in records:
        t=r[REMARK]; order_match=ORDER.search(t); order=order_match.group(1).upper() if order_match else ''
        cont=bool(CONT.search(t)); mark=markers(t); p,top=paint_codes(t); batches=batch_ids(t)
        codes={m.group(1).upper() for m in PAINT.finditer(t)}
        paired=batch_pairs(t); front_batches={b for b,c in paired if c in set(top.split(' / ')) or c==p}
        if not front_batches and not paired: front_batches=set(batches)
        evidence=[]; refs=[]
        # Exclude explicit different coating jobs or PVF only mentioned as next/previous process.
        other=bool(re.search(r'試塗\s*(?:訂單)?\s*\([^)]*(?:TEXTURE|輝彩|SMP|PE製程)[^)]*\)',t,re.I) or re.search(r'PVF(?:結束|製程結束)|後續.{0,12}(?:接續|接著)試塗PVF',t,re.I))
        if pvf_current_keyword(t) and not other: evidence.append('PVF關鍵字')
        if not other and any(c.startswith('PNB') for c in codes): evidence.append('PNB塗料代碼')
        inferred={batch_map[b] for b in front_batches if b in batch_map}
        if inferred and (not codes or bool(codes & inferred)) and not other:
            evidence.append('塗料批號比對')
            refs=[str(i) for b in front_batches if b in batch_map for i in batch_evidence.get((b,batch_map[b]),[])][:30]
            if not top and not p and len(inferred)==1:
                c=next(iter(inferred)); p=c if c.startswith('PNBP') else ''; top='' if p else c
        for item in evidence: identified[item]+=1
        pno,multi,pnote=pass_info(t); actual,changed=route_mode(t,multi); fr,plain=generic_result(t)
        trial_kind=bool(re.search(r'產品試製|試塗',norm(r['停機代號說明'])))
        trial_text=bool(re.search(r'試塗|試覆塗',t))
        # A user-selected PVF worksheet supplies resin scope, not proof of a trial.
        # Never silently override explicit contradictory resin information.
        if selected_pvf and not other and not evidence and (trial_text or trial_kind or cont):
            evidence.append('指定PVF工作表')
            identified.setdefault('指定PVF工作表',0); identified['指定PVF工作表']+=1
        is_scope=bool(evidence and not other and (trial_text or (trial_kind and (mark or fr or plain))))
        gap=None
        if active and pd.notna(r[DATE]) and pd.notna(active['last_date']) and pd.notna(r['_clock']) and pd.notna(active['last_clock']):
            gap=(r[DATE]-active['last_date']).days*1440+float(r['_clock'])-float(active['last_clock'])
        ns=[n for n,_,_ in mark]; lastmax=max(active['obs'],default=0) if active else 0
        same_paint=bool(active and top and active['top'] and top==active['top'])
        same_batch=bool(active and front_batches and active['batches'] and front_batches==active['batches'])
        same_order=bool(active and order and order==active['order'])
        compatible=bool(active and (not order or not active['order'] or same_order) and (not pno or not active['pass'] or pno==active['pass']) and (not top or not active['top'] or same_paint) and (not front_batches or not active['batches'] or same_batch))
        sequential=bool(ns and min(ns)>1 and min(ns)==lastmax+1 and (same_paint or same_batch or same_order or (cont and compatible and gap is not None and 0<=gap<=180)))
        handover=bool(trial_kind and cont and re.search(r'交接|交班',t) and not ns and not fr and not plain)
        # Different activity or a clear material change terminates the link, not the next row's trial.
        if active and not trial_kind and CHANGE.search(norm(r['停機代號說明'])) and not cont: active=None; compatible=False
        observed=bool(mark or fr or plain or handover)
        link=bool(active and compatible and gap is not None and 0<=gap<=180 and trial_kind and observed and not other and not active['hard_closed'] and not (1 in ns) and (sequential or (cont and (not ns or min(ns)>lastmax or (min(ns)==lastmax and same_batch)))) and (not active['closed'] or sequential or (cont and (same_batch or same_paint or same_order))))
        if link and not evidence: evidence.append('關聯紀錄'); identified['關聯紀錄']+=1
        if not link and not is_scope:
            if evidence and not other and (trial_text or trial_kind): candidates.append({**{k:r.get(k) for k in ['原始列號',DATE,MIN,REMARK]},'PVF判定依據':' / '.join(evidence),'判定':'非試塗或關聯待確認'})
            continue
        # A continuation with no observed result cannot become a new trial solely by its keyword.
        if not link and (cont or not trial_kind and same_order) and not observed:
            candidates.append({**{k:r.get(k) for k in ['原始列號',DATE,MIN,REMARK]},'PVF判定依據':' / '.join(evidence),'判定':'承接來源待確認'}); continue
        if not link:
            active={'id':f'E{r["原始列號"]:06d}','date':r[DATE],'order':order,'pass':pno,'multi':multi,'primer':p,'top':top,'batches':set(front_batches),'evidence':set(evidence),'actual':actual,'changed':changed,'rows':[],'obs':{},'final':'','plain':'','flags':set(),'closed':False,'hard_closed':False,'last_date':r[DATE],'last_clock':r['_clock']}
            events.append(active)
            if cont: active['flags'].add('承接來源待確認')
            if selected_pvf and evidence==['指定PVF工作表']: active['flags'].add('PVF依指定工作表，請核對')
            if ns and min(ns)>1: active['flags'].add('起始試塗次序待確認')
        else: active['flags'].add('自動合併，請核對')
        if handover: active['flags'].add('交接時間已另列，不計入試塗停機')
        if pnote and pnote!='明示單PASS': active['flags'].add(pnote)
        if not active['order'] and order: active['order']=order
        if not active['pass'] and pno: active['pass']=pno
        active['multi']|=multi; active['batches'].update(front_batches); active['evidence'].update(evidence)
        if changed=='是': active['changed']='是'; active['actual']=actual
        if re.search(r'改回第一PASS|試塗2PASS的第一PASS',t,re.I) and active['actual']=='單PASS': active['actual']='多/單PASS混合'; active['changed']='是'; active['multi']=True
        if not active['primer']: active['primer']=p
        elif p and p!=active['primer']: active['flags'].add('底漆代碼不一致')
        if not active['top']: active['top']=top
        active['rows'].append({**r,'_handover':handover}); active['last_date']=r[DATE]; active['last_clock']=r['_clock']
        for n,res,pos in mark:
            old=active['obs'].get(n,{'res':'','text':[]})
            if old['res'] and res and old['res']!=res: active['flags'].add(f'第{n}次結果衝突'); old['res']=''
            elif res: old['res']=res
            old['text'].append(f"Excel列{r['原始列號']}："+t[pos:pos+180]); active['obs'][n]=old
        if fr: active['final']=fr
        if plain: active['plain']=plain
        active['hard_closed']=bool(STOP.search(t) or RETURN.search(t) or NO_PRODUCTION.search(t)); active['closed']=bool(active['hard_closed'] or (mark and mark[-1][1]=='OK'))
        rows.append({'事件編號':active['id'],'原始列號':r['原始列號'],'工作表':source_sheet,'Source_File':r.get('Source_File',''),DATE:r[DATE],'開始時間':norm(r['開始時間']),'結束時間':norm(r['結束時間']),MIN:r[MIN],'計入試塗停機':not handover,'停機代號說明':r['停機代號說明'],REMARK:t,'PVF判定依據':' / '.join(evidence),'批號比對來源列號':', '.join(refs),'連結方式':('試塗交接' if handover else '次序/批號/代碼及時間相符' if link else '新事件候選')})
    # Order-level classification before analysis filters; ambiguous route changes marked, not guessed.
    multi_orders={e['order'] for e in events if e['order'] and e['multi']}
    result=[]; detail=[]
    for e in events:
        ts='\n\n'.join(r[REMARK] for r in e['rows']); obs=e['obs']; flags=e['flags']; nmax=max(obs,default=0)
        order_type=MULTI if e['multi'] or (e['order'] and e['order'] in multi_orders) else NORMAL
        if not e['order']: flags.add('訂單號碼未確認')
        if order_type==MULTI and not e['pass'] and e['actual']!='單PASS': flags.add('PASS序號未確認')
        if not e['top']: flags.add('面漆代碼未確認')
        lasttext=e['rows'][-1][REMARK]; first=obs.get(1,{}).get('res','')
        n=np.nan; lower=float(nmax) if nmax else np.nan; suggested=np.nan; method='待確認'; basis='無完整次數紀錄'; inferred_first=''
        last_marks=markers(lasttext)
        last_segment=lasttext[last_marks[-1][2]:] if last_marks else lasttext
        pending=bool((RETRY.search(last_segment) or re.search(r'再試|重試',last_segment)) and not (nmax and obs.get(nmax,{}).get('res')=='OK'))
        final,production,final_basis,chosen,terminal=outcome(ts,lasttext,obs,e['final'],e['plain'],e['hard_closed'],pending)
        if '矛盾' in final_basis: flags.add(final_basis)
        if not final: flags.add('最終結果待確認')
        if '推定' in final_basis: flags.add('最終結果/生產判定含推定，請核對')
        if chosen and chosen in obs and final=='OK':
            if obs[chosen]['res']=='NG': flags.add('採用條件與明示NG矛盾'); final= ''; production=UNKNOWN; final_basis+='；採用條件與明示NG矛盾'; terminal=False
            elif not obs[chosen]['res']: obs[chosen]['res']='OK'; obs[chosen]['inferred']=True
        if chosen and chosen not in obs: flags.add('採用次序無實測紀錄，請核對')
        first=obs.get(1,{}).get('res','')
        explicit_total=re.search(r'試塗\s*(?:共|合計)\s*('+NUM+r')\s*次|(?:共|合計)試塗\s*('+NUM+r')\s*次',ts)
        retry_count=infer_retry_count(lasttext,obs,final,terminal,chosen,flags)
        if explicit_total:
            k=number(explicit_total.group(1) or explicit_total.group(2))
            if k>=nmax: n=float(k); basis=explicit_total.group()
        elif retry_count is not None:
            suggested=float(retry_count); lower=suggested; method='合理推定'; basis=f'第{nmax}次NG＋調整再試＋本筆試塗結果OK；未見額外試塗，推定第{retry_count}次；自動納入統計'
        elif nmax and terminal and not (pending and (not final or (final=='OK' and obs[nmax].get('res')=='NG' and not chosen))) and (not chosen or chosen<=nmax):
            n=float(nmax); basis=f'最高明示試塗序次：第{nmax}次；'+('退料/結束' if e['hard_closed'] else '有結束結果')
        elif (not nmax and not e['final'] and len(e['rows'])==1 and terminal
              and (e['plain']=='OK' or (e['plain']=='NG' and production=='退料'))
              and not RETRY.search(ts) and not re.search(r'後續試塗|再次試塗|多次試塗|反覆試塗|重複試塗',ts)
              and single_measurement_set(ts)):
            suggested=1.; lower=1.; inferred_first=e['plain']; method='合理推定'; basis='單筆試塗結果及量測（含正背面），未見再試；自動納入統計'
        elif nmax: basis=f'已記錄第{nmax}次，未能確認結束/總次數'
        if first=='NG' and final=='OK' and (pd.isna(lower) or lower<2): lower=2.; basis+='；首試NG、最終OK，至少2次'
        if pd.notna(n):
            if pd.notna(lower) and n<lower: n=np.nan; flags.add('次數與結果矛盾')
            else: lower=n; method='明確紀錄'
        if not nmax and (e['plain'] or e['final']) and pd.isna(lower): lower=1.
        if pd.isna(n): flags.add('試塗次數待確認')
        if not first: flags.add('首次結果待確認')
        # A nonterminal ordinal NG is an observation, not a final result.
        # Final result determined above; retry wording alone is not a terminal decision.
        # Generic OK alone is not automatically first-pass OK. A deviation with acceptance is distinct.
        # Earlier NG is not evidence of a final concession when an explicit OK and selected trial exist.
        special=bool(production=='特採投產' or (APPROVAL.search(ts) and DEVIATION.search(ts) and not (final=='OK' and chosen)))
        if special:
            flags.add('特採/條件放行待核對')
            if first=='OK' and (nmax<=1 or re.search(r'第一次.{0,75}(?:同意|暫留)',ts)): first='特採待確認'
            if final=='OK': final='特採待確認'; production='特採待確認'; final_basis+='；條件放行待核對'
            if inferred_first=='OK': inferred_first='特採待確認'
        # Use the inferred value in the canonical event table, not only a chart copy.
        # This keeps all Tasks, Excel and Word consistent; preserve provenance and reviewability.
        if method=='合理推定' and pd.notna(suggested):
            n=suggested; lower=suggested
            if not first: first=inferred_first
            flags.discard('試塗次數待確認')
            if first: flags.discard('首次結果待確認')
            flags.add('單次試塗合理推定（已納入統計）' if suggested==1 else '再試次數合理推定（已納入統計）')
        durs=[r[MIN] for r in e['rows'] if not r['_handover']]; valid=[v for v in durs if pd.notna(v)]
        downtime=sum(valid) if len(valid)==len(durs) and valid else np.nan
        if pd.isna(downtime): flags.add('停機時間不完整')
        if pd.isna(e['date']): flags.add('日期無效')
        # Detect overlapping intervals inside events; no auto double count in this case.
        intervals=[]
        for r in e['rows']:
            if pd.notna(r[DATE]) and pd.notna(r['_clock']) and pd.notna(r['_end']):
                start=r[DATE].value//60000000000+int(r['_clock']); end=r[DATE].value//60000000000+int(r['_end']); end+=1440 if end<start else 0; intervals.append((start,end))
        intervals.sort()
        if any(b[0]<a[1] for a,b in zip(intervals,intervals[1:])): downtime=np.nan; flags.add('停機區間重疊，需確認')
        tags=[k for k,v in REASONS.items() if re.search(v,ts,re.I)]
        reason=' / '.join(tags)
        repeat='是' if (pd.notna(lower) and lower>=2) or (pd.notna(n) and n>=2) else ('否' if n==1 else UNKNOWN)
        result.append({'事件編號':e['id'],DATE:e['date'],'線別':'43CP','訂單號碼':e['order'],'訂單類型':order_type,'PASS類別':('第'+e['pass']+'PASS') if e['pass'] else ('單PASS' if e['actual']=='單PASS' else 'PASS待確認' if order_type==MULTI else '一般'), '底漆代碼':e['primer'],'面漆代碼':e['top'],'塗料批號':' / '.join(sorted(e['batches'])),'PVF判定依據':' / '.join(sorted(e['evidence'])),'實際試塗方式':e['actual'],'PASS變更':e['changed'],'試塗次數':n,'推定試塗次數':suggested,'推定首次結果':inferred_first,'次數判定方式':method,'次數判定依據':basis,'已知至少次數':lower,'首次試塗結果':first or UNKNOWN,'最終試塗結果':final or UNKNOWN,'生產判定':production,'最終結果判定依據':final_basis,'採用試塗次序':chosen or np.nan,'重複試塗':repeat,MIN:downtime,'異常標籤':reason,'主要異常':UNKNOWN,'調整方式':'','異常現象':'','異常原因':'','資料狀態':'待確認' if flags else '已確認','確認事項':'；'.join(sorted(flags)), '納入分析':True,'來源筆數':len(e['rows']),'原始列號':', '.join(str(r['原始列號']) for r in e['rows']),REMARK:ts})
        for k,v in sorted(obs.items()): detail.append({'事件編號':e['id'],'試塗序次':k,'紀錄結果':v['res'] or UNKNOWN,'結果判定方式':'依生產指示推定' if v.get('inferred') else ('明確紀錄' if v['res'] else '未註明'),'原始片段':'\n'.join(v['text'])})
    cols=['事件編號',DATE,'線別','訂單號碼','訂單類型','PASS類別','底漆代碼','面漆代碼','塗料批號','PVF判定依據','實際試塗方式','PASS變更','試塗次數','推定試塗次數','推定首次結果','次數判定方式','次數判定依據','已知至少次數','首次試塗結果','最終試塗結果','生產判定','最終結果判定依據','採用試塗次序','重複試塗',MIN,'異常標籤','主要異常','調整方式','異常現象','異常原因','資料狀態','確認事項','納入分析','來源筆數','原始列號',REMARK]
    # Public data and audit are scoped exclusively to PVF trial events.
    # Full 43CP rows and global batch index are internal lookup data only.
    links=pd.DataFrame(rows,columns=['事件編號','原始列號','工作表','Source_File',DATE,'開始時間','結束時間',MIN,'計入試塗停機','停機代號說明',REMARK,'PVF判定依據','批號比對來源列號','連結方式'])
    candidate_df=pd.DataFrame(candidates,columns=['原始列號',DATE,MIN,REMARK,'PVF判定依據','判定'])
    candidate_df=candidate_df[candidate_df['PVF判定依據'].fillna('').ne('')].copy()
    used=links['PVF判定依據'].fillna('').str.split(' / ')
    audit={'PVF試塗案件數':len(result),'PVF試塗來源紀錄筆數':len(links),'PVF自動合併紀錄筆數':max(0,len(links)-len(result)), 'PVF待確認案件數':sum(r['資料狀態']=='待確認' for r in result),'PVF其他待核對試塗紀錄筆數':len(candidate_df),**{k+'辨識筆數':int(used.map(lambda x:k in x).sum()) for k in identified}}
    return pd.DataFrame(result,columns=cols),pd.DataFrame(detail,columns=['事件編號','試塗序次','紀錄結果','結果判定方式','原始片段']),links,candidate_df,audit


# V13: concise operational view; full evidence and derived columns remain internal.
EVENT_MAIN_COLUMNS=['事件編號',DATE,'訂單號碼','訂單類型','PASS類別','底漆代碼','面漆代碼','塗料批號','試塗次數','首次試塗結果','最終試塗結果','生產判定',MIN,'異常標籤','資料狀態','確認事項','納入分析']

def event_main_view(d):
    return d[[c for c in EVENT_MAIN_COLUMNS+['改善階段'] if c in d.columns]].copy()

def unknown_count_view(d):
    cols=[*EVENT_MAIN_COLUMNS,'已知至少次數','次數判定依據','原始列號',REMARK]
    return d.loc[d['試塗次數'].isna(),[c for c in cols if c in d.columns]].sort_values(DATE).copy()

def event_export_tables(d):
    return {'試塗次數已確認案件':event_main_view(d[d['試塗次數'].notna()]),'試塗次數待確認案件':unknown_count_view(d),'試塗案件完整稽核':d.copy()}

def ensure_outcome_columns(d):
    # Older session/editor frames may predate V8. Missing is unknown, never NG/OK.
    defaults={'最終試塗結果':UNKNOWN,'生產判定':UNKNOWN,'最終結果判定依據':'缺少欄位，待確認','採用試塗次序':np.nan}
    missing=[c for c in defaults if c not in d.columns]
    if missing:
        d=d.copy()
        for c in missing: d[c]=defaults[c]
    return d

def normalize_edits(d):
    d=ensure_outcome_columns(d).copy(); d[DATE]=d[DATE].map(parse_date)
    for c in ['試塗次數','已知至少次數',MIN]: d[c]=pd.to_numeric(d[c],errors='coerce')
    for c in ['試塗次數','已知至少次數']: d.loc[(d[c]<1)|(d[c]%1!=0),c]=np.nan
    d.loc[d[MIN]<0,MIN]=np.nan
    # Exact manually corrected count takes precedence; then lower bound.
    exact=d['試塗次數'].notna(); d.loc[exact,'已知至少次數']=d.loc[exact,'試塗次數']
    d['重複試塗']=np.select([d['已知至少次數'].ge(2),d['試塗次數'].eq(1)],['是','否'],default=UNKNOWN)
    return d


def metrics(d):
    d=ensure_outcome_columns(d)
    n=len(d); valid=d['試塗次數'].dropna(); first=d['首次試塗結果']; f=first.isin(['OK','NG','特採','特採待確認']); r=d['重複試塗'].isin(['是','否']); t=d[MIN].dropna(); order=d['訂單號碼'].fillna('').astype(str).str.strip(); pct=lambda x,y: 100*x/y if y else np.nan
    o={'訂單數':order[order.ne('')].nunique(),'試塗案件數':n,'試塗次數確認件數':len(valid),'首次結果確認件數':int(f.sum()),'重複試塗確認件數':int(r.sum()),'有效停機紀錄件數':len(t),'首次試塗合格率 (%)':pct(first.eq('OK').sum(),f.sum()),'重複試塗率 (%)':pct(d['重複試塗'].eq('是').sum(),r.sum())}
    final=d['最終試塗結果']; prod=d['生產判定']; final_valid=final.isin(['OK','NG','特採']); return_valid=prod.isin(['退料','推定退料','可投產','特採投產']); returns=prod.isin(['退料','推定退料']);
    o.update({'最終結果確認件數':int(final_valid.sum()),'退料判定確認件數':int(return_valid.sum()),'明示退料件數':int(prod.eq('退料').sum()),'推定退料件數':int(prod.eq('推定退料').sum()),'試塗最終合格率 (%)':pct(final.eq('OK').sum(),final_valid.sum()),'試塗退料率 (%)':pct(returns.sum(),return_valid.sum())})
    for label,mask in [('1次',valid.eq(1)),('2次',valid.eq(2)),('3次',valid.eq(3)),('≥4次',valid.ge(4))]: o[label+'案件數']=int(mask.sum()); o[label+'比例 (%)']=pct(mask.sum(),len(valid))
    o['次數未確認案件數']=n-len(valid); o['次數未確認比例 (%)']=pct(n-len(valid),n)
    o.update({'總停機時間 (hr)':t.sum()/60 if len(t) else np.nan,'平均停機時間 (min)':t.mean(),'停機時間中位數 (min)':t.median(),'最長停機時間 (min)':t.max(),'待確認案件數':int(d['資料狀態'].ne('已確認').sum()),'特採待核對案件數':int(first.isin(['特採','特採待確認']).sum())}); return o


def grouped(d,keys):
    data=[]
    for k,g in d.groupby(keys,dropna=False,sort=True):
        k=k if isinstance(k,tuple) else (k,); data.append(dict(zip(keys,k))|metrics(g))
    return pd.DataFrame(data)


def excel_bytes(tables):
    buf=io.BytesIO()
    with pd.ExcelWriter(buf,engine='openpyxl') as w:
        for name,d in tables.items():
            if not isinstance(d,pd.DataFrame): continue
            d=d.copy(); d=d.replace([np.inf,-np.inf],np.nan)
            # Avoid formula injection from source remarks.
            for c in d.select_dtypes(include=['object','string']).columns: d[c]=d[c].map(lambda v: "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v)
            d.to_excel(w,sheet_name=name[:31],index=False); ws=w.sheets[name[:31]]; ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
            from openpyxl.styles import Font,PatternFill,Alignment
            for cell in ws[1]: cell.font=Font(bold=True,color='FFFFFF'); cell.fill=PatternFill('solid',fgColor='244A68')
            for col in ws.columns:
                letter=col[0].column_letter; ws.column_dimensions[letter].width=min(48,max(12,len(str(col[0].value))*2+2))
                for cell in col[1:]:
                    if isinstance(cell.value,float): cell.number_format='0.##'
    return buf.getvalue()

KPI=['訂單數','試塗案件數','首次試塗合格率 (%)','重複試塗率 (%)','總停機時間 (hr)','平均停機時間 (min)','停機時間中位數 (min)','最長停機時間 (min)']
RATES=['首次試塗合格率 (%)','重複試塗率 (%)']+[x+'比例 (%)' for x in BUCKETS]+['試塗最終合格率 (%)','試塗退料率 (%)']
TIME=['平均停機時間 (min)','停機時間中位數 (min)','最長停機時間 (min)']
NAMES=['訂單數','試塗案件數','試塗次數確認件數','首次結果確認件數','重複試塗確認件數','有效停機紀錄件數']+RATES+['最終結果確認件數','退料判定確認件數','明示退料件數','推定退料件數','總停機時間 (hr)']+TIME+['待確認案件數','特採待核對案件數']
COLORS=['#637b91','#287eae','#188374','#d89b41','#c56b61']

def fmt(x):
    if pd.isna(x): return '—'
    if isinstance(x,(int,float,np.number)): return f'{x:,.2f}'.rstrip('0').rstrip('.') if float(x)%1 else f'{x:,.0f}'
    return str(x)

def compare(d,phases,group=None):
    result=[]
    groups=[('',d)] if group is None else list(d.groupby(group,dropna=False))
    for name,g in groups:
        vals={p:metrics(g[g['改善階段']==p]) for p in phases}
        for k in NAMES:
            row={'評估指標':k}
            if group: row[group]=name
            row.update({p:vals[p][k] for p in phases})
            for i,j in ([(0,1)] if len(phases)==2 else [(0,1),(1,2),(0,2)]):
                x,y=vals[phases[i]][k],vals[phases[j]][k]; label=f'{phases[i]} → {phases[j]}'
                row[label]=y-x if k in RATES and pd.notna(x) and pd.notna(y) else ((y-x)/x*100 if k in TIME and pd.notna(x) and pd.notna(y) and x!=0 else np.nan)
            result.append(row)
    return pd.DataFrame(result)

def savings(d,phases):
    work=d[d[MIN].notna()].copy(); work=work[~work['PASS類別'].eq('PASS待確認')]; work['比較群組']=np.where(work['訂單類型'].eq(NORMAL),NORMAL,work['PASS類別']); rows=[]
    for pair in ([(0,1)] if len(phases)==2 else [(0,1),(1,2),(0,2)]):
        a,b=[phases[i] for i in pair]
        for key,g in work.groupby('比較群組'):
            before=g.loc[g['改善階段'].eq(a),MIN]; after=g.loc[g['改善階段'].eq(b),MIN]
            rows.append({'比較階段':a+' → '+b,'比較群組':key,'改善前有效件數':len(before),'改善後有效件數':len(after),'改善前平均(min)':before.mean(),'改善後平均(min)':after.mean(),'預估節省(hr)':(before.mean()-after.mean())*len(after)/60 if len(before) and len(after) else np.nan})
    return pd.DataFrame(rows)

def paint_comparison(d,field,phases):
    rows=[]; d=d[d[field].fillna('').ne('')].copy(); d=d[~d[field].str.contains(' / ',regex=False,na=False)]
    for key,g in d.groupby(field):
        before,after=[metrics(g[g['改善階段']==p]) for p in [phases[0],phases[-1]]]; x=before[TIME[0]]; y=after[TIME[0]]
        rows.append({field:key,'改善前案件數':before['試塗案件數'],'改善後案件數':after['試塗案件數'],'改善前首次結果確認件數':before['首次結果確認件數'],'改善後首次結果確認件數':after['首次結果確認件數'],'改善前有效停機紀錄件數':before['有效停機紀錄件數'],'改善後有效停機紀錄件數':after['有效停機紀錄件數'],'改善前首次合格率 (%)':before[RATES[0]],'改善後首次合格率 (%)':after[RATES[0]],'首次合格率變化 (pp)':after[RATES[0]]-before[RATES[0]],'改善前平均停機(min)':x,'改善後平均停機(min)':y,'平均停機改善率 (%)':(x-y)/x*100 if pd.notna(x) and x>0 else np.nan})
    return pd.DataFrame(rows)

# V18: independent extraction of documented abnormalities from every observed trial.
LAYERS=['面漆','底漆','背底漆','背面漆','正面（層別未明）','背面（層別未明）','製程因素','塗層未確認']
LAYER_RE=re.compile(r'背(?:面)?底漆|背底(?![漆膜])|背底(?=膜厚)|背面漆|背漆|正面底漆|正面底|正底漆|面底漆|面底|正底|底漆|正面漆|面漆|正面|背面')
FAULTS={
    '膜厚不足':r'(?:膜厚|總膜厚)[^,，。;；/\n]{0,12}?(?:不足|過低|偏低|低於下限)',
    '膜厚過高':r'(?:膜厚|總膜厚)[^,，。;；/\n]{0,12}?(?:過高|偏高|超過|超標|高於上限)',
    '膜厚異常':r'膜厚(?:不符|異常|NG)',
    '色差異常':r'色差[^,，。;；/\n]{0,20}?(?:過大|不符|不符合|超規|超過|異常|明顯|NG|有落差)|偏色',
    '光澤不足':r'光澤[^,，。;；/\n]{0,15}?(?:不足|過低|偏低|低於下限)',
    '光澤過高':r'光澤[^,，。;；/\n]{0,18}?(?:過高|偏高|超過|超標)',
    '光澤異常':r'光澤(?:不符|異常|NG)',
    '流動性異常':r'流動性(?:不佳|差|異常)|漆盤[^,，。;；/\n]{0,15}溢出',
    '黏度異常':r'(?:黏度|粘度)[^,，。;；/\n]{0,10}?(?:過高|過低|異常|不足)',
    '表面品質異常':r'(?:表面|樣態|塗抹|塗膜|輥面)[^,，。;；/\n]{0,12}?(?:不佳|不良|NG|異常|不均|不符)|髮絲(?:紋路|紋)?|顆粒(?:感)?|氣泡|火山孔|游痕|水痕|龜裂|輥痕|壓痕|刮傷|浮色|污染',
    '物性異常':r'MEK[^,，。;；/\n]{0,22}?(?:NG|見底漆|脫漆|試驗差)|鉛筆硬度[^,，。;；/\n]{0,15}?NG|物性(?:不符|異常|NG)',
    '塗料異常':r'油漆異常|塗料異常|不相容',
    '設備/製程異常':r'輥輪[^,，。;；/\n]{0,8}?(?:異常|損傷)|電腦色差板異常|設備異常|水壓不足|導板掉落|邊波產出NG'
}
FAULT_RE={k:re.compile(v,re.I) for k,v in FAULTS.items()}
FAULT_COLUMNS=['事件編號','試塗序次','試塗結果','異常塗層','塗料代碼','塗料批號','異常內容','原始列號','判定依據']

def layer_name(token):
    if token in ('背底','背底漆','背面底漆'): return '背底漆'
    if token in ('背面漆','背漆'): return '背面漆'
    if token=='背面': return '背面（層別未明）'
    if token=='正面': return '正面（層別未明）'
    if token in ('正面漆','面漆'): return '面漆'
    return '底漆'


def layer_materials(event, source):
    """Explicit labels and nearest code/batch only; never assign front batch to rear."""
    pairs={l:set() for l in LAYERS}; codes={l:set() for l in LAYERS}
    for _,r in source.iterrows():
        t=r[REMARK]; matches=list(PAINT.finditer(t))
        for m in matches:
            pre=t[max(0,m.start()-22):m.start()]
            ls=list(LAYER_RE.finditer(pre)); layer=None
            if ls and re.fullmatch(r'[\s:：/]*',pre[ls[-1].end():]): layer=layer_name(ls[-1].group())
            elif m.group().upper().startswith('PNBP'): layer='底漆'
            elif m.group().upper().startswith('PNB') and m.group().upper() in str(event.get('面漆代碼','')).split(' / '): layer='面漆'
            if layer:
                code=m.group().upper(); codes[layer].add(code)
                pairs[layer].update(b for b,c in batch_pairs(t) if c==code)
        # A rear paint with a batch remains rear, even if its exact layer is unknown.
    for layer,col in [('面漆','面漆代碼'),('底漆','底漆代碼')]:
        codes[layer].update(c for c in norm(event.get(col,'')).split(' / ') if c)
    return {l:(' / '.join(sorted(codes[l])),' / '.join(sorted(pairs[l]))) for l in LAYERS}


def explicit_material_scope(text):
    """A paint declaration is evidence of the tested layer, not proof of material root cause."""
    layers=set(); unresolved=False
    for m in PAINT.finditer(text):
        pre=text[max(0,m.start()-26):m.start()]
        ls=list(LAYER_RE.finditer(pre))
        if ls and re.fullmatch(r'[\s:：/]*',pre[ls[-1].end():]):
            lay=layer_name(ls[-1].group())
            if lay in ('面漆','底漆','背底漆','背面漆'): layers.add(lay)
            else: unresolved=True
        elif m.group().upper().startswith('PNBP'):
            layers.add('底漆')
        else:
            # An unlabelled additional code might refer to another layer.
            unresolved=True
    return layers,unresolved


def single_trial_layer(text, materials, src):
    layers,unresolved=explicit_material_scope(text)
    if unresolved: return None
    if len(layers)==1: return next(iter(layers))
    if layers: return None
    # For a continuation without a paint declaration, use event scope only if unique.
    declared=set(); uncertain=False
    for t in src[REMARK]:
        ls,u=explicit_material_scope(t); declared.update(ls); uncertain|=u
    actual={l for l in ('面漆','底漆','背底漆','背面漆') if materials[l][0]}
    return next(iter(declared)) if len(declared)==1 and not uncertain and actual==declared else None


def fault_segments(text):
    """Observed ordinal headings, including 試1, 第一次:膜厚不足. Ignore prospective instructions."""
    starts=[]
    for m in ORD.finditer(text):
        tail=text[m.end():]; prefix=text[max(0,m.start()-18):m.start()]
        if re.search(r'(?:指示以|採用|依|以|預計|預定|若|待|準備)\s*$',prefix): continue
        if not re.match(r'\s*(?:[:(\[]|試塗(?:結果|\s*\d)|OK|NG)',tail,re.I): continue
        if re.match(r'\s*條件',tail): continue
        starts.append((m.start(),number(m.group(1) or m.group(2))))
    if not starts: return [(None,text)]
    out=[(None,text[:starts[0][0]])]
    for i,(s,n) in enumerate(starts): out.append((n,text[s:starts[i+1][0] if i+1<len(starts) else len(text)]))
    return out


def extract_faults(events, links, detail=None):
    rows=[]; assessments=[]
    observations={} if detail is None else {(r['事件編號'],r['試塗序次']):r['紀錄結果'] for _,r in detail.iterrows()}
    for _,event in events.iterrows():
        eid=event['事件編號']; src=links[links['事件編號'].eq(eid)]; materials=layer_materials(event,src)
        items=[]
        for _,r in src.iterrows():
            if not bool(r.get('計入試塗停機',True)): continue
            scope_layer=single_trial_layer(r[REMARK],materials,src)
            for n,segment in fault_segments(r[REMARK]):
                # Remove trial headings referring to prior dates/pass and standard-check lists.
                segment=re.sub(r'試塗\s*\([^)]*\)', '', segment, flags=re.I)
                segment=re.sub(r'因第\s*\d+\s*pass[^。\n)]*', '', segment, flags=re.I)
                segment=re.sub(r'\d{1,2}/\d{1,2}試塗[^,，。\n]*退料','',segment)
                # Clause-level context only. No layer inherited from the material header.
                for clause in re.split(r'[,，。;；\n/&、]+',segment):
                    clause=clause.strip()
                    if not clause or re.match(r'^(?:物性\s*:|用途\s*:|若|假如|預計)',clause): continue
                    # Repeated routine test specification is not an abnormality.
                    if '彎曲' in clause and 'NG' not in clause: continue
                    for category,pattern in FAULT_RE.items():
                        for m in pattern.finditer(clause):
                            tail=clause[m.end():m.end()+12]; before=clause[:m.start()]
                            if re.search(r'無|沒有|未出現|未發現|未見|無明顯',before[-8:]): continue
                            if re.match(r'\s*(?:OK|正常|符合|已改善|消失)',tail,re.I): continue
                            if category=='表面品質異常' and re.search(r'龜裂\s*\d+T|脫漆\s*\d+T',clause,re.I) and 'NG' not in clause: continue
                            ls=list(LAYER_RE.finditer(clause[:m.end()]))
                            layer='塗層未確認'
                            # A layer label must precede or be part of the fault, and not be a measurement or a corrective action.
                            if ls:
                                last=ls[-1]; gap=clause[last.end():m.start()]
                                if last.start()<=m.start() and len(gap)<=22 and not re.search(r'\d+(?:\.\d+)?\s*(?:um|GU)|調整|添加|加溶劑|更換|導致|造成|確認|量測',gap,re.I):
                                    layer=layer_name(last.group())
                                # MEK 見底漆 is the test outcome, not evidence of primer material failure.
                                if category=='物性異常' and last.start()>m.start(): layer='塗層未確認'
                            if category=='設備/製程異常': layer='製程因素'
                            inferred_layer=False
                            if layer=='塗層未確認' and scope_layer and not ls and not re.search(r'爐溫|線速|設備|輥輪|導板|水壓',clause) and category!='物性異常':
                                layer=scope_layer; inferred_layer=True
                            # Shared explicit layer construction: 面漆及面底漆膜厚過高.
                            targets=[layer]
                            if layer!='塗層未確認' and len(ls)>=2 and re.fullmatch(r'\s*(?:及|與|和|跟|並)\s*',clause[ls[-2].end():ls[-1].start()]):
                                targets=list(dict.fromkeys([layer_name(ls[-2].group()),layer]))
                            for lay in targets:
                                trial=n
                                if trial is None and event.get('試塗次數')==1: trial=1
                                status=observations.get((eid,trial),UNKNOWN)
                                if trial==1 and status==UNKNOWN: status=event.get('首次試塗結果',UNKNOWN)
                                code,batch=materials.get(lay,('',''))
                                items.append({'事件編號':eid,'試塗序次':trial if trial else np.nan,'試塗結果':status,'異常塗層':lay,'塗料代碼':code,'塗料批號':batch,'異常內容':category,'原始列號':str(r['原始列號']),'判定依據':clause+(' ｜ 依單一試塗塗層合理推定' if inferred_layer else '')})
        # Deduplicate a repeated summary or repeated same category within a trial. Unknown ordinal remains separate only if no corresponding numbered occurrence.
        merged={}
        for item in items:
            n=item['試塗序次']; k=(None if pd.isna(n) else int(n),item['異常塗層'],item['異常內容'])
            if k in merged:
                for col in ['原始列號','判定依據']:
                    if item[col] not in merged[k][col].split(' ｜ '): merged[k][col]+=' ｜ '+item[col]
            else: merged[k]=item
        for k in list(merged):
            if k[0] is not None: continue
            match=[q for q in merged if q[0] is not None and q[1:]==k[1:]]
            if match:
                # Attach summary evidence only if exactly one numbered occurrence can be matched.
                if len(match)==1:
                    for col in ['原始列號','判定依據']: merged[match[0]][col]+=' ｜ '+merged[k][col]
                del merged[k]
        rows.extend(merged.values())
        positive={k[1] for k in merged}; has_any=bool(merged)
        allclean=bool(event.get('試塗次數')==1 and event.get('首次試塗結果')=='OK' and event.get('最終試塗結果')=='OK' and not has_any and not norm(event.get('異常標籤','')))
        for layer in LAYERS:
            # Negative evidence is only accepted for a documented layer in a clean single trial, or explicit layer OK.
            explicit_ok=any(re.search(r'(?:'+{'面漆':'正面漆|(?<!背)面漆','底漆':'正底漆|面底漆|面底|(?<!背)(?<!面)底漆','背底漆':'背底漆|背底','背面漆':'背面漆|背漆'}.get(layer,r'(?!)')+r')[^,，。;；/\n]{0,12}(?:膜厚|色差|光澤|表面品質|樣態)?\s*[:：]?\s*(?:OK|合格|正常)',r[REMARK],re.I) for _,r in src.iterrows())
            declared_layer=single_trial_layer('',materials,src)
            known=layer in positive or (allclean and layer==declared_layer) or (explicit_ok and allclean)
            assessments.append({'事件編號':eid,'異常塗層':layer,'可判定':known})
    return pd.DataFrame(rows,columns=FAULT_COLUMNS),pd.DataFrame(assessments,columns=['事件編號','異常塗層','可判定'])


def fault_comparison(events,faults,assess,phases):
    out=[]; ids=set(events['事件編號']); f=faults[faults['事件編號'].isin(ids)]
    pairs=list(f[['異常塗層','異常內容']].drop_duplicates().itertuples(index=False,name=None))
    for layer,category in pairs:
        for phase in phases:
            g=events[events['改善階段'].eq(phase)]; gi=set(g['事件編號'])
            valid=set(assess.loc[assess['異常塗層'].eq(layer)&assess['可判定']&assess['事件編號'].isin(gi),'事件編號'])
            bad=set(f.loc[f['異常塗層'].eq(layer)&f['異常內容'].eq(category)&f['事件編號'].isin(gi),'事件編號'])
            valid|=bad
            out.append({'異常塗層':layer,'異常內容':category,'改善階段':phase,'異常案件數':len(bad),'可判定案件數':len(valid),'全部案件數':len(gi),'異常資訊待確認件數':len(gi-valid),'異常發生率 (%)':100*len(bad)/len(valid) if valid else np.nan})
    return pd.DataFrame(out,columns=['異常塗層','異常內容','改善階段','異常案件數','可判定案件數','全部案件數','異常資訊待確認件數','異常發生率 (%)'])


def fault_summary(rt,phases):
    rows=[]
    for (layer,category),g in rt.groupby(['異常塗層','異常內容'],sort=False):
        rec={'異常塗層':layer,'異常內容':category}; rates={}
        for p in phases:
            a=g[g['改善階段'].eq(p)].iloc[0]; v=a['異常發生率 (%)']; rates[p]=v
            rec[p]=f'{fmt(v)}% ({int(a["異常案件數"])}/{int(a["可判定案件數"])})' if pd.notna(v) else '—'
        for i,j in ([(0,1)] if len(phases)==2 else [(0,1),(1,2),(0,2)]):
            rec[f'{phases[i]}→{phases[j]} (pp)']=rates[phases[j]]-rates[phases[i]]
        rows.append(rec)
    return pd.DataFrame(rows)


FOCUS_LAYERS = ('面漆','底漆')


def task5_summary(events, faults, assess, phases=()):
    """One management table: event counts, comparable layer-specific phase rates."""
    ids=set(events['事件編號'])
    f=faults[faults['事件編號'].isin(ids)&faults['異常塗層'].isin(FOCUS_LAYERS)].copy()
    cols=['異常塗層','異常項目','異常案件數']+list(phases or ['整體期間'])+(['整體變化 (pp)'] if len(phases)>1 else [])
    rt=fault_comparison(events,f,assess,phases) if phases else fault_comparison(events.assign(改善階段='整體期間'),f,assess,['整體期間'])
    out=[]
    for (layer,cat),g in rt.groupby(['異常塗層','異常內容'],sort=False):
        row={'異常塗層':layer,'異常項目':cat,'異常案件數':int(f.loc[f['異常塗層'].eq(layer)&f['異常內容'].eq(cat),'事件編號'].nunique())}
        rates=[]
        for phase in phases or ['整體期間']:
            r=g[g['改善階段'].eq(phase)].iloc[0]; v=r['異常發生率 (%)']; rates.append(v)
            row[phase]=f'{fmt(v)}% ({int(r["異常案件數"])}/{int(r["可判定案件數"])})' if pd.notna(v) else '—'
        if len(phases)>1: row['整體變化 (pp)']=round(rates[-1]-rates[0],2) if pd.notna(rates[-1]) and pd.notna(rates[0]) else np.nan
        out.append(row)
    table=pd.DataFrame(out,columns=cols)
    if not table.empty:
        table=table.assign(_layer=table['異常塗層'].map({'面漆':0,'底漆':1})).sort_values(['_layer','異常案件數','異常項目'],ascending=[True,False,True]).drop(columns='_layer').reset_index(drop=True)
    return table,rt


def fault_pareto_fig(faults):
    """Known ordinal occurrences only. Both bars and cumulative line share 0–100% axis."""
    import plotly.graph_objects as go
    known=faults[faults['試塗序次'].notna()&faults['異常塗層'].isin(FOCUS_LAYERS)]
    p=known.groupby(['異常塗層','異常內容']).size().rename('發生次數').reset_index().sort_values(['發生次數','異常塗層','異常內容'],ascending=[False,True,True])
    f=go.Figure(); total=int(p['發生次數'].sum())
    if total:
        labels=(p['異常塗層']+'－'+p['異常內容']).tolist(); shares=p['發生次數']/total*100; cumulative=(p['發生次數'].cumsum()/total*100).clip(0,100); cumulative.iloc[-1]=100.0
        f.add_bar(x=labels,y=shares,name='異常占比',marker_color=p['異常塗層'].map({'面漆':'#397fbe','底漆':'#318b72'}).tolist(),text=[f'{fmt(v)}%<br>({int(n)}次)' for v,n in zip(shares,p['發生次數'])],textposition=['inside' if v>=15 else 'outside' for v in shares],textangle=0,cliponaxis=False,customdata=p['發生次數'].tolist(),hovertemplate='%{x}<br>異常占比：%{y:.2f}%<br>發生次數：%{customdata}次<extra></extra>')
        f.add_scatter(x=labels,y=cumulative,name='累積比例',mode='lines+markers+text',line=dict(color='#d89038'),marker=dict(color='#d89038'),text=[f'{fmt(v)}%' for v in cumulative],textposition=['bottom center' if v>=90 else 'top center' for v in cumulative],cliponaxis=False,hovertemplate='累積比例：%{y:.2f}%<extra></extra>')
        f.update_xaxes(type='category',categoryorder='array',categoryarray=labels)
    else: f.add_annotation(text='無可辨識試塗次序的面漆／底漆異常',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    f.update_yaxes(range=[0,100],tickvals=[0,20,40,60,80,100],ticksuffix='%',title='異常占比／累積比例 (%)')
    f.update_layout(meta={'pareto_percent':True})
    return f


def fault_compare_fig(rt,layer,phases):
    import plotly.graph_objects as go
    f=go.Figure(); q=rt[rt['異常塗層'].isin(FOCUS_LAYERS) if layer is None else rt['異常塗層'].eq(layer)].copy()
    q['項目']=q['異常塗層']+'－'+q['異常內容'] if layer is None else q['異常內容']
    order=q.groupby(['異常塗層','項目'])['異常案件數'].sum().reset_index(); order['_layer']=order['異常塗層'].map({'面漆':0,'底漆':1}).fillna(2); cats=order.sort_values(['_layer','異常案件數','項目'],ascending=[True,False,True])['項目'].tolist()
    for p,color in zip(phases,['#ce7265','#318b72'] if len(phases)==2 else ['#ce7265','#dfa84e','#318b72']):
        g=q[q['改善階段'].eq(p)].set_index('項目').reindex(cats); y=g['異常發生率 (%)']
        text=[f'{fmt(v)}% ({int(k)}/{int(n)})' if pd.notna(v) else '' for v,k,n in zip(y,g['異常案件數'],g['可判定案件數'])]
        f.add_bar(y=cats,x=y,name=p,orientation='h',marker_color=color,text=text,textposition=['inside' if pd.notna(v) and v>=72 else 'outside' for v in y],cliponaxis=False,customdata=np.column_stack([g['異常案件數'],g['可判定案件數'],g['全部案件數']]),hovertemplate='%{y}<br>%{x:.2f}%<br>異常/可判定：%{customdata[0]:.0f}/%{customdata[1]:.0f}<br>全部案件：%{customdata[2]:.0f}<extra>%{fullData.name}</extra>')
    f.update_layout(barmode='group',bargap=.28,bargroupgap=.08); f.update_yaxes(categoryorder='array',categoryarray=cats[::-1],title='異常項目'); f.update_xaxes(range=[0,100],tickvals=[0,20,40,60,80,100],ticksuffix='%',title='異常發生率');
    if not cats: f.add_annotation(text='無可比較異常紀錄',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    return f


def default_phase_windows(lo,hi,mode):
    a=dt.date(2023,11,15); b=dt.date(2024,1,8)
    # Historical boundaries remain stable even when upload contains only a later subset.
    return [(min(lo,a-dt.timedelta(days=1)),a-dt.timedelta(days=1)),(a,max(hi,a))] if mode=='兩階段' else [(min(lo,a-dt.timedelta(days=1)),a-dt.timedelta(days=1)),(a,b-dt.timedelta(days=1)),(b,max(hi,b))]


def reason_table(d, phases):
    out=[]
    for p in phases:
        g=d[d['改善階段'].eq(p)]; known=g['異常標籤'].fillna('').ne('') | g['首次試塗結果'].eq('OK')
        for r in REASONS:
            count=int(g['異常標籤'].fillna('').str.split(' / ').map(lambda x:r in x).sum()); out.append({'改善階段':p,'異常類別':r,'案件數':count,'可辨識案件數':int(known.sum()),'全部案件數':len(g),'異常發生率 (%)':100*count/known.sum() if known.sum() else np.nan})
    return pd.DataFrame(out)

def word_bytes(tables,figures,settings):
    from docx import Document
    from docx.shared import Inches,Pt
    from docx.oxml.ns import qn
    import matplotlib; matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for name in ['Noto Sans CJK TC','Noto Sans CJK JP','Microsoft JhengHei','Arial Unicode MS']:
        if any(f.name==name for f in font_manager.fontManager.ttflist): plt.rcParams['font.family']=name; break
    plt.rcParams['axes.unicode_minus']=False
    doc=Document(); style=doc.styles['Normal']; style.font.name='Arial'; style.font.size=Pt(9); style._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft JhengHei')
    doc.add_heading('43CP PVF 試塗效率與塗料品質改善成效分析',0); doc.add_paragraph(settings); doc.add_paragraph('以試塗事件為統計單位；多PASS與試塗次數分開。次數分布僅以已確認或合理推定次數之案件為分母；次數未確認另表、另圖，不影響其他有效指標；首次合格率與重複試塗率各用確認件數。最終合格率使用已確認OK、NG、特採；退料率使用已確認退料（含推定）或可投產案件，單純NG而未明退料者不納入。符合單次或再試次數合理推定條件者自動納入統計，保留推定依據；其餘未確認資料須核對。停機為紀錄時間，非純試塗時間。次數趨勢圖僅顯示有相應案件的期間，省略空白期間；柱高為案件數。日期比較不代表因果。Word固定頁寬，密集標籤如無法安全排版則省略；完整數值請查統計表或網頁互動圖。異常分析涵蓋所有試塗次序；Pareto僅計可辨識次序之異常，同事件同次序同層同類去重；改善比較以該層可判定案件為分母，未知不等於無異常。')
    for name,d in tables.items():
        if name.endswith('異常發生率稽核') or name=='停機時間最長TOP10' or name in ['試塗異常明細表','試塗案件','試塗次數已確認案件','試塗次數待確認案件','次數待確認明細','試塗案件完整稽核','試塗明細','來源紀錄','其他候選','PVF待核對試塗紀錄','原始資料','資料稽核','訂單批號追溯'] or d.empty: continue
        doc.add_heading(name,1)
        if len(d.columns)>10:
            # Wide tables are transposed in chunks, or split into readable column blocks.
            for j in range(1,len(d.columns),7):
                sub=d.iloc[:,[0]+list(range(j,min(j+7,len(d.columns))))]; add_word_table(doc,sub.head(35))
        else: add_word_table(doc,d.head(35))
        if len(d)>35: doc.add_paragraph('完整明細請參閱Excel（本表顯示前35筆）。')
    for name,fig in figures.items():
        try:
            f,ax=plt.subplots(figsize=(8,3.8)); traces=list(fig.data); typ=traces[0].type if traces else ''
            if (fig.layout.meta or {}).get('pareto_percent') and traces:
                bar,line=traces; xx=np.arange(len(bar.x)); yy=np.asarray(bar.y,dtype=float)
                ax.bar(xx,yy,color=list(bar.marker.color),width=.62,label=bar.name)
                ax.plot(xx,np.asarray(line.y,dtype=float),marker='o',color='#d89038',label=line.name)
                for i,v in enumerate(line.y): ax.annotate(f'{fmt(v)}%',(i,v),xytext=(0,-5 if v>=90 else 5),textcoords='offset points',ha='center',va='top' if v>=90 else 'bottom',fontsize=7,color='#b87525')
                ax.set_xticks(xx,[f'{x}\n{fmt(v)}% ({int(n)}次)' for x,v,n in zip(bar.x,bar.y,bar.customdata)],rotation=40,ha='right',fontsize=8); ax.set_ylim(0,100); ax.set_yticks(np.arange(0,101,20),[f'{v}%' for v in range(0,101,20)]); ax.set_ylabel('異常占比／累積比例 (%)')
            elif typ=='box':
                arrays=[np.asarray(t.y,dtype=float) for t in traces if len(t.y)]; labels=[t.name for t in traces if len(t.y)]; ax.boxplot(arrays,labels=labels,showmeans=True,showfliers=True)
            elif typ=='bar' and getattr(traces[0],'orientation',None)=='h':
                labels=list(traces[0].y); f.set_size_inches(8,max(3.4,len(labels)*.85+1.5)); yy=np.arange(len(labels)); w=.72/max(1,len(traces))
                for j,t in enumerate(traces):
                    xx=np.asarray(t.x,dtype=float); pos=yy+(j-(len(traces)-1)/2)*w
                    ax.barh(pos,xx,height=w*.9,label=t.name,color=t.marker.color)
                    for x,y,txt in zip(xx,pos,t.text):
                        if np.isfinite(x): ax.annotate(str(txt),(x,y),xytext=(-4 if x>=72 else 4,0),textcoords='offset points',va='center',ha='right' if x>=72 else 'left',fontsize=7,color='white' if x>=72 else '#203344')
                ax.set_yticks(yy,labels); ax.invert_yaxis(); ax.set_xlim(0,100); ax.set_xticks([0,20,40,60,80,100]); ax.set_xticklabels(['0%','20%','40%','60%','80%','100%']); ax.set_xlabel('異常發生率')
            elif typ=='scatter' and all(getattr(t,'mode',None) in ('markers','markers+text') for t in traces):
                for t in traces:
                    ax.scatter(t.x,t.y,label=t.name); 
                    for x,y,lab in zip(t.x,t.y,t.text if t.text is not None else ['']*len(t.x)): ax.annotate(str(lab),(x,y),xytext=(0,7),textcoords='offset points',ha='center',fontsize=7)
                ax.axhline(0,color='gray',lw=.8); ax.axvline(0,color='gray',lw=.8)
            else:
                labels=list(fig.layout.xaxis.categoryarray) if fig.layout.xaxis.categoryarray else list(dict.fromkeys(str(x) for t in traces for x in t.x)); loc={x:i for i,x in enumerate(labels)}; bottom=np.zeros(len(labels)); stacked=getattr(fig.layout,'barmode',None)=='stack'
                for j,t in enumerate(traces):
                    xx=np.array([loc[str(x)] for x in t.x]); yy=np.array([float(y) if y is not None else np.nan for y in t.y]);
                    if t.type=='bar':
                        w=.7/max(1,len(traces)); ax.bar(xx if stacked else xx+(j-(len(traces)-1)/2)*w,yy,width=.7 if stacked else w,bottom=bottom[xx] if stacked else None,label=t.name,color=getattr(t.marker,'color',None) or COLORS[j%len(COLORS)]); 
                        if t.text is not None:
                            for k,(xv,yv,txt) in enumerate(zip(xx,yy,t.text)):
                                if pd.notna(yv) and (yv>0 or '首次試塗合格率期間比較' in name) and txt not in (None,''):
                                    tx=xv if stacked else xv+(j-(len(traces)-1)/2)*w
                                    ty=bottom[xv]+yv/2 if stacked else yv
                                    ax.annotate(str(txt).replace('<br>','\n'),(tx,ty),xytext=(0,0 if stacked else 3),textcoords='offset points',fontsize=7,ha='center',va='center' if stacked else 'bottom')
                        if stacked: bottom[xx]+=np.nan_to_num(yy)
                    else:
                        target=ax
                        if getattr(t,'yaxis',None)=='y2':
                            target=ax.twinx(); target.set_ylim(0,105); target.set_ylabel('%')
                        target.plot(xx,yy,marker='D' if getattr(t,'mode',None)=='markers' else 'o',linestyle='None' if getattr(t,'mode',None)=='markers' else ('--' if getattr(t.line,'dash',None)=='dash' else '-'),label=t.name,color=getattr(t.marker,'color',None) or COLORS[j%len(COLORS)])
                if getattr(fig.layout.xaxis,'type',None)=='date':
                    tickvals=fig.layout.xaxis.tickvals; ticktext=fig.layout.xaxis.ticktext
                    selected=[(loc[str(v)],lab) for v,lab in zip(tickvals,ticktext) if str(v) in loc]
                    if selected: ax.set_xticks([v for v,_ in selected]); ax.set_xticklabels([lab for _,lab in selected],rotation=35,ha='right',fontsize=8)
                    else: ax.set_xticks(range(len(labels))); ax.set_xticklabels([str(v)[:10] for v in labels],rotation=35,ha='right',fontsize=8)
                    times=np.array([pd.Timestamp(v).value for v in labels],dtype=float)
                    if len(times)>1:
                        for shape in fig.layout.shapes or []:
                            if shape.type=='rect':
                                x0,x1=np.interp([pd.Timestamp(shape.x0).value,pd.Timestamp(shape.x1).value],times,np.arange(len(times)),left=-.5,right=len(times)-.5)
                                ax.axvspan(x0,x1,color=shape.fillcolor,alpha=.07)
                    if fig.layout.yaxis.range: ax.set_ylim(*fig.layout.yaxis.range)
                else: ax.set_xticks(range(len(labels))); ax.set_xticklabels([str(x).replace('<br>','\n') for x in (fig.layout.xaxis.ticktext or labels)],rotation=35,ha='right',fontsize=8)
                if fig.layout.yaxis.range: ax.set_ylim(*fig.layout.yaxis.range)
                meta=fig.layout.meta or {}
                for j,(a,b,phase) in enumerate(meta.get('phase_groups',[])):
                    color=meta['phase_colors'][phase]; ax.axvspan(a-.5,b+.5,color=color,alpha=.075)
                    if j: ax.axvline(a-.5,color='#64748b',ls='--',lw=1)
                    ax.text((a+b)/2,1.01,phase,transform=ax.get_xaxis_transform(),ha='center',va='bottom',fontsize=8,color=color)
            ax.set_title(name,pad=22 if (fig.layout.meta or {}).get('phase_groups') else 8); ax.grid(axis='y',alpha=.2); 
            if len(traces)>1 and typ!='box': ax.legend(fontsize=7)
            f.tight_layout(); reduce_export_label_overlap(f,ax); b=io.BytesIO(); f.savefig(b,format='png',dpi=180,bbox_inches='tight'); plt.close(f); b.seek(0); doc.add_heading(name,2); doc.add_picture(b,width=Inches(6.3))
        except Exception as ex: doc.add_paragraph(f'{name}：圖表輸出失敗（{type(ex).__name__}），請由網頁下載。')
    out=io.BytesIO(); doc.save(out); return out.getvalue()

def add_word_table(doc,d):
    t=doc.add_table(rows=1,cols=len(d.columns)); t.style='Table Grid'
    for i,c in enumerate(d.columns): t.rows[0].cells[i].text=str(c)
    for r in d.itertuples(index=False,name=None):
        cells=t.add_row().cells
        for i,v in enumerate(r): cells[i].text=fmt(v)



def _scatter_labels(fig, width, height):
    """Place paint-code labels in free pixel rectangles; retain every code in hover."""
    import html
    traces=[t for t in fig.data if t.type=='scatter' and 'text' in (t.mode or '')]
    points=[]
    for t in traces:
        for x,y,lab in zip(t.x,t.y,t.text):
            if pd.notna(x) and pd.notna(y): points.append((float(x),float(y),str(lab)))
    if not points: return 0
    xs,ys,_=zip(*points)
    def bounds(v):
        lo=min(0,min(v)); hi=max(0,max(v)); span=max(hi-lo,1)
        return lo-span*.17,hi+span*.17
    xr,yr=bounds(xs),bounds(ys)
    fig.update_xaxes(range=xr); fig.update_yaxes(range=yr)
    margin=fig.layout.margin; w=width-margin.l-margin.r; h=height-margin.t-margin.b
    def pixel(x,y): return ((x-xr[0])/(xr[1]-xr[0])*w,(y-yr[0])/(yr[1]-yr[0])*h)
    pp=[pixel(x,y) for x,y,_ in points]
    occupied=[(x-8,y-8,x+8,y+8) for x,y in pp]
    def overlaps(a,b): return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]
    hidden=0
    for (x,y,lab),(px,py) in zip(points,pp):
        tw=max(48,len(lab)*8.5+12); th=23; chosen=None
        for distance in [15,35,60,95,135,185]:
            for dx,dy in [(0,distance),(0,-distance),(tw/2+distance,0),(-tw/2-distance,0),(tw/2+distance,distance),(-tw/2-distance,distance),(tw/2+distance,-distance),(-tw/2-distance,-distance)]:
                a=(px+dx-tw/2,py+dy-th/2,px+dx+tw/2,py+dy+th/2)
                if a[0]>=3 and a[1]>=3 and a[2]<=w-3 and a[3]<=h-3 and not any(overlaps(a,b) for b in occupied):
                    chosen=(dx,dy,a); break
            if chosen: break
        if chosen:
            dx,dy,a=chosen; occupied.append(a)
            fig.add_annotation(x=x,y=y,text=html.escape(lab),showarrow=True,arrowhead=0,arrowwidth=.7,arrowcolor='#82909c',ax=dx,ay=-dy,font=dict(size=13,color='#203344'),bgcolor='rgba(255,255,255,.93)',borderpad=1)
        else: hidden+=1
    for t in traces:
        t.update(mode='markers',hovertemplate='塗料代碼：%{text}<br>首次合格率變化：%{x:.2f} pp<br>平均停機改善率：%{y:.2f}%<extra></extra>')
    return hidden


def style_chart(name, fig):
    """Compact viewport-fit layout; browser resolves residual label collisions."""
    font='Microsoft JhengHei, Noto Sans CJK TC, PingFang TC, Arial, sans-serif'
    traces=list(fig.data); bars=[t for t in traces if t.type=='bar']
    horizontal=bool(bars and bars[0].orientation=='h')
    pareto=bool((fig.layout.meta or {}).get('pareto_percent'))
    categories=list(dict.fromkeys(str(x) for t in traces for x in (t.x if t.x is not None else []) if isinstance(x,str)))
    ncat=len(categories); nbar=max(1,len(bars)); stack=fig.layout.barmode=='stack'
    grouped_bars=bool(bars and not horizontal and not stack and not pareto)
    phases=(fig.layout.meta or {}).get('phase_groups',[])
    angle=-45 if ncat>10 or max((len(x) for x in categories),default=0)>12 else 0
    top=180 if phases else 125; bottom=155 if angle else 100
    width=1100; height=590; left=75; right=45
    if horizontal:
        height=min(720,max(480,46*len(bars[0].y)+210)); left=205; right=65
    if pareto: bottom=175; angle=-45 if ncat>7 else 0
    if ncat>20 and not horizontal: angle=-60; bottom=150 if not pareto else 190
    top=145 if phases else 105
    fig.update_layout(title=dict(text=name,font=dict(size=24),x=.02,xanchor='left'),template='plotly_white',colorway=COLORS,autosize=False,width=width,height=height,font=dict(family=font,size=16,color='#203344'),margin=dict(l=left,r=right,t=top,b=bottom),legend=dict(orientation='h',x=0,xanchor='left',y=1.13 if phases else 1.04,yanchor='bottom',font=dict(size=14)),paper_bgcolor='#fff',plot_bgcolor='#fff',hoverlabel=dict(font=dict(size=15,family=font)),uniformtext=dict(minsize=11,mode='hide'))
    fig.update_xaxes(showline=True,mirror=True,linecolor='#8996a3',linewidth=1,tickfont=dict(size=14),title_font=dict(size=16),automargin=True,tickangle=0 if horizontal else angle)
    fig.update_yaxes(showline=True,linecolor='#8996a3',linewidth=1,tickfont=dict(size=14),title_font=dict(size=16),automargin=True,gridcolor='#e4e9ee',tickangle=0)
    for t in traces:
        if t.type=='bar':
            t.update(textfont=dict(size=13),insidetextanchor='middle',textangle=0,cliponaxis=False)
            if grouped_bars:
                t.update(textposition='outside',outsidetextfont=dict(size=12,color='#203344'),textangle=0)
        elif t.type=='scatter':
            if 'lines' in (t.mode or ''): t.update(line=dict(width=2.5),marker=dict(size=8))
        elif t.type=='box': t.update(line=dict(width=2),marker=dict(size=8,opacity=.7))
    if grouped_bars:
        fig.update_layout(uniformtext=None)
        # Do not rely on Plotly's automatic inside/outside text resizing.
        # Extra vertical headroom accommodates two-line text at the highest bar.
        fig.update_layout(bargap=.26,bargroupgap=.15)
        yr=fig.layout.yaxis.range
        if yr and yr[1] is not None:
            vals=[float(v) for t in bars for v in t.y if pd.notna(v)]
            if vals: fig.update_yaxes(range=[yr[0],max(float(yr[1]),max(vals)*1.22+1)])
    if horizontal:
        fig.update_layout(bargap=.25,bargroupgap=.14)
        for t in bars:
            t.update(textposition=['none' if pd.isna(v) else ('inside' if float(v)>=72 else 'outside') for v in t.x],textfont=dict(size=13),insidetextfont=dict(size=13,color='white'),outsidetextfont=dict(size=13,color='#203344'))
    if pareto and len(traces)>=2:
        bar,line=traces[:2]
        # Put bar count/share on its own axis-label line. The cumulative labels
        # occupy the plot only; this also resolves the unavoidable first-point collision.
        ticktext=[f'{str(x).replace("－","<br>",1)}<br>{fmt(v)}%（{int(n)}次）' for x,v,n in zip(bar.x,bar.y,bar.customdata)]
        fig.update_xaxes(tickmode='array',tickvals=list(bar.x),ticktext=ticktext,tickangle=angle)
        bar.update(textposition='none')
        line.update(textfont=dict(size=13,color='#a76320'),textposition=['bottom center' if v>=90 else 'top center' for v in line.y])
        fig.update_yaxes(range=[0,100])
    if fig.layout.yaxis.ticksuffix=='%' and fig.layout.yaxis.tickvals:
        fig.update_yaxes(ticktext=[f'{fmt(v)}%' for v in fig.layout.yaxis.tickvals])
    if fig.layout.xaxis.ticksuffix=='%' and fig.layout.xaxis.tickvals:
        fig.update_xaxes(ticktext=[f'{fmt(v)}%' for v in fig.layout.xaxis.tickvals])
    hidden=0
    if traces and not bars and all(t.type=='scatter' and 'lines' not in (t.mode or '') for t in traces):
        hidden=_scatter_labels(fig,width,height)
    meta=dict(fig.layout.meta or {}); meta.update(viewport_fit=True,hidden_scatter_labels=hidden); fig.update_layout(meta=meta)
    return fig


def chart_html(fig, name):
    """Fit viewport, then suppress only colliding rendered SVG labels."""
    import html
    config={'toImageButtonOptions':{'format':'png','filename':name,'scale':2},'displaylogo':False,'responsive':True}
    body=fig.to_html(full_html=False,include_plotlyjs=True,config=config,div_id='pvf_chart',default_width='100%')
    script=r"""<script>(function(){
    const gd=document.getElementById('pvf_chart'),host=document.getElementById('pvf_host');
    let queued=false,resizing=false;
    const sel='.barlayer .bartext, .scatterlayer .textpoint text, .infolayer .annotation-text, .xaxislayer-above .xtick text, .yaxislayer-above .ytick text';
    function overlaps(a,b){return a.right+2>b.left&&a.left-2<b.right&&a.bottom+2>b.top&&a.top-2<b.bottom;}
    function resolve(){
      if(!gd._fullLayout)return;
      const nodes=[...gd.querySelectorAll(sel)];
      if(gd._fullLayout.barmode==='group'){
        nodes.filter(e=>e.classList.contains('bartext')&&e.classList.contains('bartext-outside')).forEach(e=>{
          const tf=e.getAttribute('transform')||'';
          e.setAttribute('transform',tf.replace(/scale\([^)]*\)/g,''));
          e.style.fontSize='11px';
        });
      }
      nodes.forEach(e=>{if(e.dataset.pvfBase){e.setAttribute('transform',e.dataset.pvfBase);delete e.dataset.pvfBase;}if(e.dataset.pvfHidden==='1'){e.style.visibility='';delete e.dataset.pvfHidden;}});
      let occupied=[],hidden=0;const frame=host.getBoundingClientRect();
      const keep=e=>{
        if(!e.textContent.trim()||getComputedStyle(e).display==='none'||getComputedStyle(e).visibility==='hidden')return;
        let r=e.getBoundingClientRect();if(!r.width||!r.height)return;
        if(e.classList.contains('bartext-outside')&&gd._fullLayout.barmode==='group'&&!gd.data.some(t=>t.orientation==='h')&&occupied.some(b=>overlaps(r,b))){
          const base=e.getAttribute('transform')||'';
          for(const dy of [12,24,36]){e.setAttribute('transform','translate(0,-'+dy+') '+base);const shifted=e.getBoundingClientRect();if(!occupied.some(b=>overlaps(shifted,b))&&shifted.top>=frame.top+100){e.dataset.pvfBase=base;r=shifted;break;}e.setAttribute('transform',base);}
        }
        if(r.left<frame.left-1||r.right>frame.right+1||occupied.some(b=>overlaps(r,b))){e.style.visibility='hidden';e.dataset.pvfHidden='1';hidden++;}else occupied.push(r);
      };
      nodes.filter(e=>e.classList.contains('annotation-text')).forEach(keep);
      nodes.filter(e=>e.closest('.xtick,.ytick')).forEach(keep);
      nodes.filter(e=>!e.classList.contains('annotation-text')&&!e.closest('.xtick,.ytick')).sort((a,b)=>a.getBoundingClientRect().left-b.getBoundingClientRect().left||a.getBoundingClientRect().top-b.getBoundingClientRect().top).forEach(keep);
      host.dataset.hiddenLabels=String(hidden);
    }
    function schedule(){if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;resolve();});}
    function resize(){if(!gd._fullLayout||resizing)return;const w=Math.max(1,Math.floor(host.clientWidth));if(Math.abs(gd._fullLayout.width-w)>2){resizing=true;Plotly.relayout(gd,{width:w,autosize:false}).then(()=>{resizing=false;schedule();}).catch(()=>{resizing=false;});}else schedule();}
    function init(){if(!gd._fullLayout||!gd.on){setTimeout(init,30);return;}gd.on('plotly_afterplot',schedule);if(window.ResizeObserver)new ResizeObserver(resize).observe(host);window.addEventListener('resize',resize);resize();}
    init();})();</script>"""
    return '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>'+html.escape(name)+'</title><style>html,body{margin:0;background:#fff;width:100%;}#pvf_host{width:100%;overflow:hidden;box-sizing:border-box;} .plotly-graph-div{max-width:100%;}</style></head><body><div id="pvf_host">'+body+'</div>'+script+'</body></html>'


def reduce_export_label_overlap(fig, ax):
    """Final renderer check for Word/PNG: move colliding labels or omit them, never alter data."""
    from matplotlib.text import Annotation
    fig.canvas.draw(); renderer=fig.canvas.get_renderer(); occupied=[]
    # Phase headers remain fixed; data labels may move within the plotting area.
    for t in ax.texts:
        if not isinstance(t,Annotation) and t.get_text():
            occupied.append(t.get_window_extent(renderer).expanded(1.05,1.1))
    bounds=ax.get_window_extent(renderer)
    for t in ax.texts:
        if not isinstance(t,Annotation) or not t.get_text(): continue
        original=t.get_position(); isoffset=t.anncoords=='offset points'; found=False
        for dx,dy in [(0,0),(0,10),(0,-10),(12,0),(-12,0),(12,12),(-12,12),(0,23),(0,-23)]:
            if not isoffset and (dx or dy): continue
            t.set_position((original[0]+dx,original[1]+dy))
            box=t.get_window_extent(renderer).expanded(1.04,1.08)
            if box.x0>=bounds.x0-3 and box.x1<=bounds.x1+3 and box.y0>=bounds.y0-4 and box.y1<=bounds.y1+12 and not any(box.overlaps(b) for b in occupied):
                occupied.append(box); found=True; break
        if not found: t.set_visible(False)


def manual_date(text):
    """Strict, unambiguous manual date input; blank is not an error."""
    s=str(text).strip()
    if not s: return None
    if not re.fullmatch(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',s):
        raise ValueError('日期格式：YYYY/MM/DD')
    y,m,day=map(int,re.split(r'[-/]',s)); return dt.date(y,m,day)


def trend_intervals(overall, period, phases=(), windows=()):
    """Split calendar periods at exact phase boundaries, never mix phases in one bin."""
    freq={'月':'M','季':'Q','年':'Y'}[period]
    lo=pd.Timestamp(overall[0]).normalize(); hi=pd.Timestamp(overall[1]).normalize()+pd.Timedelta(days=1)
    ranges=[(p,pd.Timestamp(w[0]).normalize(),pd.Timestamp(w[1]).normalize()+pd.Timedelta(days=1)) for p,w in zip(phases,windows)]
    bins=[]
    for p in pd.period_range(lo,hi-pd.Timedelta(days=1),freq=freq):
        a=max(lo,p.start_time); b=min(hi,(p+1).start_time)
        cuts=sorted({a,b,*[v for _,s,e in ranges for v in (s,e) if a<v<b]})
        base=p.strftime('%Y/%m') if period=='月' else str(p)
        for s,e in zip(cuts,cuts[1:]):
            phase=next((n for n,l,r in ranges if l<=s<r),'未選期間')
            label=base if len(cuts)==2 else base+' ['+s.strftime('%m/%d')+'–'+(e-pd.Timedelta(days=1)).strftime('%m/%d')+']'
            bins.append(dict(label=label,start=s,end=e,phase=phase))
    return bins


def mark_trend_phases(fig, bins, labels, phases):
    if not phases or not labels: return
    lookup={b['label']:b['phase'] for b in bins}; palette={p:c for p,c in zip(phases,['#64748b','#347cbd','#28856d'])}; palette['未選期間']='#a1a1aa'
    groups=[]
    for i,label in enumerate(labels):
        phase=lookup[label]
        if groups and groups[-1][2]==phase: groups[-1]=(groups[-1][0],i,phase)
        else: groups.append((i,i,phase))
    for j,(a,b,phase) in enumerate(groups):
        color=palette[phase]
        fig.add_shape(type='rect',xref='x',yref='paper',x0=a-.5,x1=b+.5,y0=0,y1=1,fillcolor=color,opacity=.075,line_width=0,layer='below')
        if j: fig.add_shape(type='line',xref='x',yref='paper',x0=a-.5,x1=a-.5,y0=0,y1=1,line=dict(color='#64748b',dash='dash',width=1.8))
        fig.add_annotation(x=(a+b)/2,y=1.035,xanchor='center',xref='x',yref='paper',text=(chr(65+list(phases).index(phase)) if phase in phases and b-a+1<=2 else phase),hovertext=phase,showarrow=False,font=dict(size=13,color=color),yanchor='bottom')
    fig.update_layout(meta={'phase_groups':groups,'phase_colors':palette})


def trend_figures(d, overall, period, chart_type, phases=(), windows=()):
    """Monthly trend, with exact phase-aware bins and separate missing-count audit."""
    import plotly.graph_objects as go
    bins=trend_intervals(overall,period,phases,windows); labels=[b['label'] for b in bins]
    work=d.copy(); work['期間']=''; work['改善階段']='未選期間'
    for b in bins:
        mask=work[DATE].ge(b['start'])&work[DATE].lt(b['end'])
        work.loc[mask,'期間']=b['label']; work.loc[mask,'改善階段']=b['phase']
    work=work[work['期間'].ne('')]
    monthly=grouped(work,['期間','訂單類型','改善階段'])
    if monthly.empty: return monthly,{}
    monthly['_sort']=monthly['期間'].map({lab:i for i,lab in enumerate(labels)}); monthly=monthly.sort_values(['_sort','訂單類型']).drop(columns='_sort').reset_index(drop=True)
    def series(typ): return monthly[monthly['訂單類型'].eq(typ)].set_index('期間').reindex(labels)
    if chart_type not in set(monthly['訂單類型']): chart_type=monthly['訂單類型'].iloc[0]
    g=series(chart_type); f1=go.Figure(); f2=go.Figure(); f3=go.Figure()
    title='統計月份' if period=='月' else '統計期間'
    def axis(fig,ls,suffix=''):
        fig.update_xaxes(type='category',categoryorder='array',categoryarray=ls,title=title+suffix)
        mark_trend_phases(fig,bins,ls,phases)
    known=g[g['試塗次數確認件數'].fillna(0).gt(0)]; kx=list(known.index)
    for name,color in zip(BUCKETS,['#318b72','#6395c6','#e3ab52','#cf6a60']):
        counts=known[name+'案件數']; pct=known[name+'比例 (%)']; n=known['試塗次數確認件數']
        f1.add_bar(x=kx,y=counts,name=name,marker_color=color,text=[f'{int(c)}件' if c>0 else '' for c in counts],textposition='inside',textangle=0,textfont=dict(color='#203344' if name=='3次' else '#ffffff'),customdata=np.column_stack([pct,n]),hovertemplate='案件數：%{y:.0f}件<br>比例：%{customdata[0]:.2f}%<br>次數已確認案件：%{customdata[1]:.0f}件<extra>%{fullData.name}</extra>')
    f1.update_layout(barmode='stack',bargap=.23); axis(f1,kx,'（有已確認案件）')
    f1.update_yaxes(title='試塗案件數 (件)',rangemode='tozero',dtick=1 if known.empty or known['試塗次數確認件數'].max()<=15 else None)
    if known.empty: f1.add_annotation(text='所選範圍無已確認試塗次數',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    else:
        f1.update_yaxes(range=[0,max(1,float(known['試塗次數確認件數'].max())*1.22)])
        for label,n in zip(kx,known['試塗次數確認件數']): f1.add_annotation(x=label,y=n,text=f'共{int(n)}件',showarrow=False,yshift=13,font=dict(size=13,color='#203344'))
    unknown=g[g['次數未確認案件數'].fillna(0).gt(0)]; ux=list(unknown.index)
    f4=go.Figure(go.Bar(x=ux,y=unknown['次數未確認案件數'],name='次數待確認',marker_color='#9a9da6',text=[f'{int(n)}件' for n in unknown['次數未確認案件數']],textposition='outside',textangle=0,cliponaxis=False,customdata=np.column_stack([unknown['試塗案件數'],unknown['次數未確認比例 (%)']]),hovertemplate='待確認：%{y:.0f}件<br>全部案件：%{customdata[0]:.0f}件<br>待確認比例：%{customdata[1]:.2f}%<extra></extra>'))
    axis(f4,ux,'（有待確認案件）'); f4.update_yaxes(title='待確認案件數 (件)',rangemode='tozero',dtick=1)
    if unknown.empty: f4.add_annotation(text='無待確認試塗次數案件',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    else: f4.update_yaxes(range=[0,max(1.5,float(unknown['次數未確認案件數'].max())*1.25)])
    # Grouped bars show the actual numerator/denominator, including explicit 0%; absent results stay blank.
    types=[(t,c) for t,c in [(NORMAL,'#347cbd'),(MULTI,'#d6923d')] if t in set(monthly['訂單類型'])]
    def _ok_count(s, lab):
        try:
            v=s.loc[lab, RATES[0]]; q=s.loc[lab, '首次結果確認件數']
            if pd.notna(v) and pd.notna(q) and q>0:
                return round(float(v)*float(q)/100.0)
        except Exception:
            pass
        return np.nan
    # Only show months where at least one order type has at least one first-pass OK case.
    rx=[]
    for lab in labels:
        show=False
        for t,_ in types:
            s=series(t)
            k=_ok_count(s, lab)
            if pd.notna(k) and k>0:
                show=True; break
        if show: rx.append(lab)
    for typ,color in types:
        a=series(typ).reindex(rx); y=a[RATES[0]]; n=a['首次結果確認件數']; ok=(y*n/100).round()
        text=[]; pos=[]; yy=[]
        for v,k,q in zip(y,ok,n):
            if pd.notna(v) and pd.notna(q) and q>0 and pd.notna(k):
                if float(k)>0 and float(v)>0:
                    text.append(f'{fmt(v)}%<br>({int(k)}/{int(q)})')
                    pos.append('outside')
                    yy.append(v)
                else:
                    text.append(''); pos.append('none'); yy.append(v)
            else:
                text.append(''); pos.append('none'); yy.append(v)
        f2.add_bar(x=rx,y=yy,name=typ,marker_color=color,text=text,textposition=pos,textangle=0,cliponaxis=False,insidetextanchor='middle',textfont=dict(size=11),customdata=np.column_stack([ok,n]),hovertemplate='首次合格率：%{y:.2f}%<br>首次OK：%{customdata[0]:.0f}件<br>首次結果確認件數：%{customdata[1]:.0f}件<extra>%{fullData.name}</extra>')
    f2.update_layout(barmode='group',bargap=.25,bargroupgap=.08,uniformtext_minsize=10,uniformtext_mode='hide'); axis(f2,rx,'（有有效首次結果）'); f2.update_yaxes(range=[0,112],tickvals=[0,20,40,60,80,100],ticksuffix='%',title='首次試塗合格率')
    if not any(pd.notna(series(t)[RATES[0]]).any() for t,_ in types): f2.add_annotation(text='無有效首次試塗結果',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    timed=g[g['有效停機紀錄件數'].fillna(0).gt(0)]; tx=list(timed.index)
    for col,color in zip(TIME,['#347cbd','#31917b','#c66b4d']):
        f3.add_bar(x=tx,y=timed[col],name=col,marker_color=color,text=timed[col].map(fmt),textposition='outside',textangle=0,cliponaxis=False,customdata=timed['有效停機紀錄件數'],hovertemplate='%{y:.2f} min<br>有效停機紀錄件數：%{customdata:.0f}<extra>%{fullData.name}</extra>')
    f3.update_layout(barmode='group',bargap=.25,bargroupgap=.08); axis(f3,tx,'（有有效停機紀錄）'); f3.update_yaxes(title='停機時間 (min)',rangemode='tozero')
    if tx:
        f3.update_yaxes(range=[0,max(1,float(timed[TIME[-1]].max())*1.22)])
        f3.update_xaxes(tickmode='array',tickvals=tx,ticktext=[f'{x}<br>({int(n)}件)' for x,n in zip(tx,timed['有效停機紀錄件數'])])
    else: f3.add_annotation(text='無有效停機紀錄',xref='paper',yref='paper',x=.5,y=.5,showarrow=False)
    return monthly,{chart_type+' 試塗次數分布趨勢':f1,'首次試塗合格率期間比較':f2,chart_type+' 試塗停機時間期間比較':f3,chart_type+' 試塗次數待確認案件趨勢':f4}


def choose_source_sheet(b):
    """Select the largest worksheet with the required source headers; no cross-sheet duplication."""
    with pd.ExcelFile(io.BytesIO(b)) as book:
        compatible=[]
        for i,name in enumerate(book.sheet_names):
            header=book.parse(name,nrows=0)
            if not set(REQUIRED).issubset({norm(c) for c in header.columns}):
                continue
            # Read a single required column to measure actual data rows, not formatted empty rows.
            line=book.parse(name,usecols=lambda c:norm(c)=='線別')
            n43=int(line.iloc[:,0].map(norm).str.upper().eq('43CP').sum())
            compatible.append((n43,len(line),name.casefold()=='sheet1',-i,name))
        if not compatible:
            raise ValueError('找不到包含必要欄位的原始資料工作表：'+', '.join(REQUIRED))
        return max(compatible)[-1]


def main():
    import streamlit as st
    import plotly.graph_objects as go
    import plotly.express as px
    st.set_page_config(page_title='43CP PVF 試塗分析',layout='wide',initial_sidebar_state='expanded')
    st.markdown("<style>[data-testid='stMainBlockContainer'], .main .block-container {max-width: 100%; padding-left: 2rem; padding-right: 2rem;}</style>", unsafe_allow_html=True)
    st.title('43CP PVF 試塗效率與塗料品質改善成效分析系統')
    st.caption(f'{APP_VERSION}｜分析範圍：43CP PVF 試塗；自動選取原始資料工作表及辨識PVF。')
    pages=['Task 1｜資料擷取與整理','Task 2｜試塗現況與趨勢分析','Task 3｜改善前後成效分析','Task 4｜塗料代碼別分析','Task 5｜異常原因分析','分析結果輸出']
    # V3: horizontal navigation in the main (right) workspace.
    # Keep the full page values and the existing session-state key unchanged.
    nav_labels=dict(zip(pages,['Task 1｜資料整理','Task 2｜現況趨勢','Task 3｜改善成效','Task 4｜塗料分析','Task 5｜異常原因','報告輸出']))
    page=st.radio('功能導覽',pages,format_func=lambda p:nav_labels[p],horizontal=True,key='task_navigation',label_visibility='collapsed')
    st.divider()
    with st.sidebar:
        st.header('原始資料上傳')
        upload=st.file_uploader('上傳原始Excel資料',type=['xlsx','xls'],key='source_upload')
    if upload is None:
        st.info('請在左側上傳Excel，先於Task 1確認試塗資料，再切換至其他Task。')
        st.stop()
    raw=upload.getvalue(); fileid=hashlib.sha256(raw).hexdigest()[:16]
    @st.cache_data(show_spinner=False)
    def source_sheet(b,version): return choose_source_sheet(b)
    @st.cache_data(show_spinner=False)
    def load(b,s,version):
        df=pd.read_excel(io.BytesIO(b),sheet_name=s); return parse_source(df,s,selected_pvf=False)
    try:
        with st.spinner('自動選取原始工作表及擷取PVF試塗紀錄…'):
            sheet=source_sheet(raw,APP_VERSION)
            events,details,links,candidates,audit=load(raw,sheet,APP_VERSION)
        source_mode='自動辨識PVF'
        st.sidebar.caption('資料工作表：'+sheet+'｜PVF自動辨識')
    except Exception as ex: st.error(f'讀取失敗：{ex}'); st.stop()
    if events.empty: st.warning('未找到PVF試塗候選事件。請檢查欄位或原始備註。'); st.stop()
    key=APP_VERSION+'_'+fileid+'_'+sheet
    existing=st.session_state.get('edited')
    if st.session_state.get('dataset_key')!=key or not isinstance(existing,pd.DataFrame) or not set(events.columns).issubset(existing.columns):
        st.session_state['dataset_key']=key; st.session_state['edited']=events.copy(); st.session_state['editor_version']=0; st.session_state.pop('word_report',None); st.session_state.pop('excel_report',None)
    if page==pages[0]:
        st.header('Task 1｜資料擷取與整理')
        with st.expander('資料稽核與事件確認（建議先檢查）',expanded=True):
            cs=st.columns(4)
            for c,(label,val) in zip(cs,[('PVF試塗案件數',len(events)),('PVF來源紀錄筆數',len(links)),('PVF自動合併紀錄筆數',max(0,len(links)-len(events))),('PVF待確認案件數',audit['PVF待確認案件數'])]): c.metric(label,fmt(val))
            st.caption("僅顯示PVF試塗案件及其來源紀錄；PVF其他待核對紀錄不計入統計。含覆塗、試製或特殊核准者仍須確認。")
            st.info('分析工作表：'+sheet+'｜'+source_mode)
            st.caption('依PVF、PNB、批號及關聯紀錄自動辨識；符合單次或再試次數推定條件者自動納入次數KPI（保留判定依據）；合併及PASS變更需核對；交接時間不計入試塗停機。')
        edit=st.session_state['edited'].copy(); edit[DATE]=pd.to_datetime(edit[DATE],errors='coerce')
        statuses=['OK','NG','特採','特採待確認',UNKNOWN]
        cfg={'事件編號':st.column_config.TextColumn(disabled=True),'線別':st.column_config.TextColumn(disabled=True),'原始列號':st.column_config.TextColumn(disabled=True),REMARK:st.column_config.TextColumn(disabled=True,width='large'),'來源筆數':st.column_config.NumberColumn(disabled=True),'試塗次數':st.column_config.NumberColumn(min_value=1,step=1,format='%d'),'已知至少次數':st.column_config.NumberColumn(min_value=1,step=1,format='%d'),MIN:st.column_config.NumberColumn(min_value=0,format='%.2f'),'首次試塗結果':st.column_config.SelectboxColumn(options=statuses),'最終試塗結果':st.column_config.SelectboxColumn(options=statuses),'生產判定':st.column_config.SelectboxColumn(options=['可投產','不投產','退料','推定退料','特採投產','特採待確認',UNKNOWN]),'最終結果判定依據':st.column_config.TextColumn(disabled=True,width='large'),'訂單類型':st.column_config.SelectboxColumn(options=[NORMAL,MULTI]),'資料狀態':st.column_config.SelectboxColumn(options=['已確認','待確認']),'主要異常':st.column_config.SelectboxColumn(options=[UNKNOWN,*REASONS.keys(),'其他']),'納入分析':st.column_config.CheckboxColumn(),'重複試塗':st.column_config.TextColumn(disabled=True)}
        st.subheader('PVF 試塗次數已確認案件')
        st.caption('包含明確紀錄、合理推定與人工確認；待確認次數案件另列。兩表修正後按下方按鈕一次儲存。')
        confirmed=edit[edit['試塗次數'].notna()].copy()
        pending=edit[edit['試塗次數'].isna()].copy()
        with st.form('edit_form_'+key+'_'+str(st.session_state['editor_version'])):
            st.caption(f'已確認次數：{len(confirmed)}件')
            edited_confirmed=st.data_editor(event_main_view(confirmed),column_order=EVENT_MAIN_COLUMNS,column_config=cfg,hide_index=True,height=390,num_rows='fixed',use_container_width=True,key='editor_known_'+key+'_'+str(st.session_state['editor_version']))
            st.subheader(f'試塗次數待確認案件（{len(pending)}件）')
            st.caption('請對照原始備註與判定依據；可直接填寫試塗次數，儲存後移至已確認表。其餘有效指標仍納入分析。')
            pending_view=unknown_count_view(pending)
            readonly=['已知至少次數','次數判定依據','原始列號',REMARK]
            edited_pending=st.data_editor(pending_view,column_order=[*EVENT_MAIN_COLUMNS,*readonly],column_config={**cfg,'已知至少次數':st.column_config.NumberColumn(disabled=True),'次數判定依據':st.column_config.TextColumn(disabled=True,width='large')},hide_index=True,height=390,num_rows='fixed',use_container_width=True,key='editor_pending_'+key+'_'+str(st.session_state['editor_version']))
            saved=st.form_submit_button('套用人工確認及修正',type='primary')
        if saved:
            merged=edit.set_index('事件編號',drop=False).copy()
            for supplied in [edited_confirmed,edited_pending]:
                supplied=supplied.set_index('事件編號',drop=False)
                for c in EVENT_MAIN_COLUMNS:
                    if c!='事件編號' and c in supplied.columns and c in merged.columns:
                        merged.loc[supplied.index,c]=supplied[c]
            edited=merged.reset_index(drop=True)
            changed_count=~(edited['試塗次數'].eq(edit['試塗次數'])|(edited['試塗次數'].isna()&edit['試塗次數'].isna())); edited.loc[changed_count,'次數判定方式']='人工確認'; edited.loc[changed_count,'次數判定依據']='人工修正（原始紀錄保留）';
            st.session_state['edited']=normalize_edits(edited); st.session_state['editor_version']+=1; st.session_state.pop('word_report',None); st.session_state.pop('excel_report',None); st.rerun()
        with st.expander('完整稽核與原始紀錄（需要時查看）',expanded=False):
            ed=normalize_edits(st.session_state['edited']);
            cov=metrics(ed); st.dataframe(pd.DataFrame([{'資料項目':'試塗次數','有效件數':cov['試塗次數確認件數']},{'資料項目':'首次結果','有效件數':cov['首次結果確認件數']},{'資料項目':'最終結果','有效件數':cov['最終結果確認件數']},{'資料項目':'退料判定','有效件數':cov['退料判定確認件數']},{'資料項目':'重複試塗','有效件數':cov['重複試塗確認件數']},{'資料項目':'停機時間','有效件數':cov['有效停機紀錄件數']}]).assign(總案件=len(ed)),hide_index=True)
            tabs=st.tabs(['完整案件稽核','PVF來源紀錄','PVF逐次紀錄（擷取證據）','PVF待核對試塗紀錄','PVF辨識統計'])
            for tab,table in zip(tabs,[ed,links,details,candidates,pd.DataFrame([audit])]):
                with tab: st.dataframe(table,use_container_width=True,hide_index=True)
        st.download_button('下載標準化資料與稽核 Excel',excel_bytes({**event_export_tables(ed),'試塗明細':details,'來源紀錄':links,'PVF待核對試塗紀錄':candidates,'資料稽核':pd.DataFrame([audit])}),'PVF_normalized.xlsx')
        if st.button('還原自動擷取結果'):
            st.session_state['edited']=events.copy(); st.session_state['editor_version']+=1; st.rerun()
    ed=normalize_edits(st.session_state['edited']); ed=ed[ed['納入分析'].fillna(False)&ed[DATE].notna()].copy()
    if ed.empty: st.warning('無有效日期或納入分析案件。'); st.stop()
    lo,hi=ed[DATE].min().date(),ed[DATE].max().date()
    with st.sidebar:
        st.header('全域分析條件設定')
        order_type=st.selectbox('訂單類型',['全部訂單',NORMAL,MULTI],key='order_type_v10')
        # Keep the existing chart switch visible, directly below the global order filter.
        chart_type=st.radio('圖表顯示訂單類型',[NORMAL,MULTI],horizontal=True,key='chart_order_type',help='只切換分布、停機等分組圖表；全部訂單的KPI、統計表及首次合格率比較不變。') if order_type=='全部訂單' else order_type
        overall=st.date_input('整體分析期間',(lo,hi),min_value=lo,max_value=hi,key='overall_'+key)
        st.subheader('改善期間設定')
        mode=st.selectbox('改善階段',['三階段','兩階段'],key='phase_mode_v18')
        phases=[A,B] if mode=='兩階段' else [A,'第一階段改善後','第二階段改善後']
        # Independent, manually typed inclusive date ranges; no default improvement dates.
        windows=[]; date_errors=[]; defaults=default_phase_windows(lo,hi,mode)
        for i,p in enumerate(phases):
            st.markdown('**'+p+'期間**')
            start_text=st.text_input('開始日期',value=defaults[i][0].strftime('%Y/%m/%d'),placeholder='YYYY/MM/DD',key=f'phase_start_{key}_{mode}_{i}')
            end_text=st.text_input('結束日期',value=defaults[i][1].strftime('%Y/%m/%d'),placeholder='YYYY/MM/DD',key=f'phase_end_{key}_{mode}_{i}')
            try:
                a,b=manual_date(start_text),manual_date(end_text)
                windows.append((a,b) if a and b else ())
            except (ValueError,OverflowError):
                windows.append(()); date_errors.append(p+'日期無效，請輸入 YYYY/MM/DD。')
        ready=all(len(w)==2 for w in windows)
        if date_errors: st.error('；'.join(date_errors))
        elif not ready: st.caption('輸入各階段起訖日期後（Enter），圖表與比較自動更新。')
        elif not all(w[0]<=w[1] for w in windows) or not all(windows[i][1]<windows[i+1][0] for i in range(len(windows)-1)): st.error('改善期間不可重疊，且開始日期不得晚於結束日期。')
        else: st.caption('改善期間已設定；跨月內界線將分段顯示。')
        with st.expander('進階篩選（選用）',expanded=False):
            passes=sorted(ed.loc[ed['訂單類型'].eq(MULTI),'PASS類別'].dropna().unique())
            pass_sel=st.multiselect('PASS類別',passes,default=passes) if order_type==MULTI else None
            primer=st.multiselect('底漆代碼',sorted(set(ed['底漆代碼'].fillna(''))-{''}))
            top=st.multiselect('面漆代碼',sorted(set(ed['面漆代碼'].fillna(''))-{''}))
            orderq=st.text_input('訂單號碼搜尋')
            only=st.checkbox('僅使用人工確認/已確認案件',False)
        with st.expander('各Task分析設定',expanded=False):
            period=st.radio('Task 2｜時間單位',['月','季','年'],index=0,horizontal=True,key='trend_unit_v11')
            field=st.radio('Task 4｜分析塗層',['面漆代碼','底漆代碼'],horizontal=True,key='paint_field')
            min_n=st.number_input('Task 4｜圖表每階段最少有效樣本數',min_value=1,value=3,step=1,key='paint_min_n')

    d=ed.copy()
    if order_type!='全部訂單': d=d[d['訂單類型'].eq(order_type)]
    if pass_sel is not None: d=d[d['PASS類別'].isin(pass_sel)]
    if only: d=d[d['資料狀態'].eq('已確認')]
    if primer: d=d[d['底漆代碼'].isin(primer)]
    if top: d=d[d['面漆代碼'].isin(top)]
    if orderq: d=d[d['訂單號碼'].fillna('').str.contains(orderq,case=False,regex=False)]
    if len(overall)!=2: st.warning('請選擇完整整體分析期間。'); st.stop()
    d=d[d[DATE].between(pd.Timestamp(overall[0]),pd.Timestamp(overall[1]))].copy()
    valid=all(len(w)==2 and w[0]<=w[1] for w in windows) and all(windows[i][1]<windows[i+1][0] for i in range(len(windows)-1))
    d['改善階段']='未選期間'
    if valid and ready:
        for p,w in zip(phases,windows): d.loc[d[DATE].between(pd.Timestamp(w[0]),pd.Timestamp(w[1])),'改善階段']=p
    compare_d=d[d['改善階段'].isin(phases)].copy(); figures={}
    scoped_links=links[links['事件編號'].isin(d['事件編號'])]
    scoped_used=scoped_links['PVF判定依據'].fillna('').str.split(' / ')
    scoped_audit={'PVF試塗案件數':len(d),'PVF試塗來源紀錄筆數':len(scoped_links),'PVF自動合併紀錄筆數':max(0,len(scoped_links)-len(d)),'PVF待確認案件數':int(d['資料狀態'].ne('已確認').sum()),**{k+'辨識筆數':int(scoped_used.map(lambda x:k in x).sum()) for k in ['PVF關鍵字','PNB塗料代碼','塗料批號比對','關聯紀錄']}}
    tables={**event_export_tables(d),'試塗明細':details[details['事件編號'].isin(d['事件編號'])],'來源紀錄':scoped_links,'資料稽核':pd.DataFrame([scoped_audit])}
    available_types=set(d['訂單類型'])
    if chart_type not in available_types and available_types:
        requested_chart_type=chart_type
        chart_type=sorted(available_types)[0]
        if page!=pages[0]: st.info(f'目前篩選範圍內無{requested_chart_type}資料，圖表暫顯示{chart_type}。請調整分析條件。')
    render=True
    def show_table(name,df):
        tables[name]=df
        if not render: return
        if df.empty: st.info('無符合條件的資料。'); return
        st.dataframe(df.round(2),use_container_width=True,hide_index=True)
    def show_fig(name,fig):
        figures[name]=style_chart(name,fig)
        if not render: return
        from streamlit.components.v1 import html as component_html
        html_doc=chart_html(fig,name)
        component_html(html_doc,height=int(fig.layout.height)+24,scrolling=False)
        st.caption('圖表自動配合畫面寬度；密集標籤僅保留不重疊者，完整數值可於滑鼠提示及統計表查看。')
        if (fig.layout.meta or {}).get('hidden_scatter_labels',0): st.caption('密集點位的部分代碼改由滑鼠提示及上方統計表查看。')
        st.download_button('下載互動圖表 HTML',html_doc,file_name=name+'.html',key='html_'+name)
    def bar(df,x,ys,stack=False):
        fig=go.Figure();
        for y in ys: fig.add_bar(x=df[x],y=df[y],name=y,text=df[y].map(fmt),textposition='auto')
        fig.update_layout(barmode='stack' if stack else 'group'); return fig
    def trends(df,x,ys):
        f=go.Figure();
        for y in ys: f.add_scatter(x=df[x],y=df[y],name=y,mode='lines+markers',connectgaps=False)
        return f
    def task2():
        if render: st.header('Task 2｜試塗現況與趨勢分析')
        if render: st.caption('整體期間內事件統計；首次合格率、重複率使用各自確認件數；次數分布僅使用已確認／合理推定次數案件；待確認案件另圖與明細，其他有效指標照常統計。')
        m=metrics(d)
        if render:
            cols=st.columns(4)
            for i,k in enumerate(KPI): cols[i%4].metric(k,fmt(m[k])+('%' if k in RATES and pd.notna(m[k]) else ''))
        coverage=['試塗案件數','試塗次數確認件數','首次結果確認件數','重複試塗確認件數','有效停機紀錄件數','待確認案件數','特採待核對案件數']
        if render:
            with st.expander('資料確認件數與統計分母'):
                show_table('指標有效樣本',pd.DataFrame([{k:m[k] for k in coverage}]))
        else: show_table('指標有效樣本',pd.DataFrame([{k:m[k] for k in coverage}]))
        if d.empty:
            if render: st.info('無符合條件的資料。')
            return
        monthly,chartset=trend_figures(d,overall,period,chart_type,phases if valid and ready else (),windows if valid and ready else ())
        if render:
            st.caption('統計單位：'+period+'；次數分布及停機趨勢：'+chart_type+'；首次合格率依全域訂單條件顯示。次數圖及首次合格率圖省略無相應案件的期間（不代表其餘月份未生產）；停機圖亦僅顯示有有效停機紀錄的期間，柱上標示分鐘數，月份下方標示有效件數。左側「圖表顯示訂單類型」可直接切換一般／多PASS訂單；時間單位可於各Task分析設定切換。')
            if valid and ready: st.caption('虛線區分改善階段；窄區段以A/B/C表示（依設定順序）。同一月份跨越改善界線時依實際日期分段統計，未選期間不歸入改善前後。')
        if render: st.caption('次數趨勢：柱高為實際案件數，色塊直接標示件數；比例見滑鼠提示及統計表（分母為次數已確認件數）。')
        for name,fig in chartset.items():
            if '次數待確認案件趨勢' not in name: show_fig(name,fig)
        maincols=['期間','改善階段','訂單類型',*KPI]
        if render:
            tables['期間統計Matrix']=monthly
            st.subheader('期間統計彙整表')
            st.dataframe(monthly[maincols].round(2),use_container_width=True,hide_index=True)
        else: show_table('期間統計Matrix',monthly.drop(columns=['次數未確認案件數','次數未確認比例 (%)'],errors='ignore'))
        tables['期間統計Matrix']=monthly.drop(columns=['次數未確認案件數','次數未確認比例 (%)'],errors='ignore')
        count_cols=['期間','改善階段','訂單類型','試塗次數確認件數',*[c+'案件數' for c in BUCKETS],*[c+'比例 (%)' for c in BUCKETS]]
        if render: st.subheader('試塗次數統計（已確認）')
        show_table('期間試塗次數已確認統計',monthly.loc[monthly['試塗次數確認件數'].gt(0),count_cols])
        if render:
            st.subheader('試塗次數待確認｜獨立稽核')
            st.caption('待確認不列入次數分布；圖表依所選圖表訂單類型，表格涵蓋全域篩選範圍。可核對原始備註，至Task 1修正。')
        for name,fig in chartset.items():
            if '次數待確認案件趨勢' in name: show_fig(name,fig)
        audit_cols=['期間','改善階段','訂單類型','試塗案件數','次數未確認案件數','次數未確認比例 (%)']
        show_table('期間次數待確認統計',monthly.loc[monthly['次數未確認案件數'].gt(0),audit_cols])
        show_table('次數待確認明細',unknown_count_view(d))
    def task3():
        if render: st.header('Task 3｜改善前後成效分析')
        if not ready:
            if render: st.info('請先在左側輸入各改善階段的起訖日期。')
        elif not valid:
            if render: st.error('改善期間不可重疊，且須依時間順序設定。')
        elif compare_d.empty:
            if render: st.warning('所選改善期間沒有符合條件的資料。')
        else:
            if render: st.caption('以生產日期分組；差異欄：比例為pp，時間為百分比（後−前）。不可由日期比較直接推論塗料因果。')
            if render: st.caption('最終合格率＝OK/已確認最終結果（OK、NG、特採）；退料率＝（明示＋推定退料）/已確認退料或可投產案件。單純NG、不投產但退料未明者不納入退料率分母；特採待確認不納入最終合格率。推定退料須核對。')
            comparison=compare(compare_d,phases,'訂單類型'); show_table('改善前後比較',comparison)
            if (compare_d['訂單類型']==MULTI).any(): show_table('多PASS工序比較',compare(compare_d[compare_d['訂單類型'].eq(MULTI)],phases,'PASS類別'))
            if render: st.caption('圖表顯示：'+chart_type+'；統計表保留所有已篩選訂單類型。')
            for typ,g in compare_d[compare_d['訂單類型'].eq(chart_type)].groupby('訂單類型'):
                gg=grouped(g,['改善階段']).set_index('改善階段').reindex(phases).reset_index(); f=go.Figure()
                for p in phases:
                    row=gg.loc[gg['改善階段']==p].iloc[0]; f.add_bar(name=p,x=BUCKETS,y=[row[x+'比例 (%)'] for x in BUCKETS],text=[f'{int(row[x+"案件數"])}件<br>{fmt(row[x+"比例 (%)"])}%' if pd.notna(row[x+'比例 (%)']) and row[x+'案件數']>0 else '' for x in BUCKETS],textposition='auto',textangle=0)
                f.update_layout(barmode='group'); f.update_yaxes(range=[0,105],ticksuffix='%',title='已確認案件比例'); show_fig(typ+' 改善前後試塗次數分布',f)
                f=go.Figure();
                for p in phases:
                    y=g.loc[g['改善階段'].eq(p),MIN].dropna(); f.add_box(y=y,name=p,boxmean=True,boxpoints='all',jitter=.25,pointpos=0)
                show_fig(typ+' 改善前後停機時間分布',f)
            if render: st.caption('試塗次數分布以各階段已確認次數案件為分母；待確認件數獨立列示，不代表NG或0次。')
            phase_audit=grouped(compare_d,['訂單類型','改善階段'])
            show_table('改善階段次數待確認統計',phase_audit[['訂單類型','改善階段','試塗案件數','試塗次數確認件數','次數未確認案件數','次數未確認比例 (%)']])
            sv=savings(compare_d,phases); show_table('預估節省停機時間',sv)
            if render and not sv.empty: st.caption('依相同一般訂單/各PASS計算；無前後有效樣本或PASS待確認者不估算。非純試塗時間，不等同實際成本節省。')
            if render:
                with st.expander('統計檢驗說明（選用）'):
                    st.write('同一訂單的多PASS並非獨立樣本；預設不執行獨立樣本p-value檢定。先檢查有效件數、製程及色號組成，再評估適合的群集/配對檢定。')
    def task4():
        if render: st.header('Task 4｜塗料代碼別分析')
        if render: st.caption(f'未識別/多代碼案件：{int((d[field].fillna("").eq("")|d[field].fillna("").str.contains(" / ",regex=False)).sum())}。不從背漆或膜厚推定底漆代碼。')
        if ready and valid and not compare_d.empty:
            for typ,g in compare_d.groupby('訂單類型'):
                pc=paint_comparison(g,field,phases); show_table(typ+' 塗料改善比較',pc)
                if typ==chart_type and not pc.empty:
                    mask=pc[['改善前首次結果確認件數','改善後首次結果確認件數','改善前有效停機紀錄件數','改善後有效停機紀錄件數']].min(axis=1)>=min_n; p=pc[mask].dropna(subset=['首次合格率變化 (pp)','平均停機改善率 (%)']);
                    if not p.empty:
                        f=go.Figure(go.Scatter(x=p['首次合格率變化 (pp)'],y=p['平均停機改善率 (%)'],text=p[field],mode='markers+text',textposition='top center',marker=dict(size=10))); f.add_hline(y=0,line_dash='dash'); f.add_vline(x=0,line_dash='dash'); f.update_xaxes(title='首次合格率變化 (pp)'); f.update_yaxes(title='平均停機改善率 (%)'); show_fig(typ+' 塗料改善成效分布',f)
        else:
            if not d.empty: show_table('塗料現況',grouped(d[d[field].fillna('').ne('')],[field,'訂單類型']))
        if render:
            with st.expander('訂單/批號歷次試塗追溯'):
                q=st.text_input('輸入訂單或塗料批號',key='history_query'); hist=ed[ed['訂單號碼'].fillna('').str.contains(q,case=False,regex=False)|ed['塗料批號'].fillna('').str.contains(q,case=False,regex=False)] if q else d
                st.dataframe(hist[[DATE,'事件編號','訂單號碼','面漆代碼','塗料批號','實際試塗方式','PASS變更','試塗次數','次數判定依據','最終試塗結果','生產判定','最終結果判定依據',MIN,'原始列號',REMARK]].sort_values(DATE),hide_index=True,use_container_width=True)
        tables['訂單批號追溯']=d[[DATE,'事件編號','訂單號碼','面漆代碼','塗料批號','實際試塗方式','PASS變更','試塗次數','次數判定依據','最終試塗結果','生產判定','最終結果判定依據',MIN,'原始列號',REMARK]]
    def task5():
        if render: st.header('Task 5｜面漆與底漆異常改善分析')
        # Keep one order scope and period scope for the summary and both charts.
        use_phases=bool(ready and valid)
        g=(compare_d if use_phases else d)
        chart_g=g[g['訂單類型'].eq(chart_type)]
        @st.cache_data(show_spinner=False)
        def get_faults(e,l,t,version): return extract_faults(e,l,t)
        faults,assess=get_faults(d,scoped_links,details,APP_VERSION)
        meta=d[['事件編號',DATE,'訂單號碼','訂單類型','PASS類別','改善階段']]
        full=faults.merge(meta,on='事件編號',how='inner')
        fc=full[full['事件編號'].isin(chart_g['事件編號'])].copy()
        primary=fc[fc['異常塗層'].isin(FOCUS_LAYERS)]
        if render:
            st.caption(f'{chart_type}｜'+('已設定改善期間' if use_phases else '整體期間')+'｜涵蓋所有試塗次序；異常塗層不等同原料根因。')
            if not use_phases: st.info('完成改善日期設定後，即可比較各階段異常發生率。')
        summary,rt=task5_summary(chart_g,faults,assess,phases if use_phases else [])
        if render: st.subheader('面漆與底漆異常改善成效彙整表')
        show_table(chart_type+' 面漆與底漆異常改善成效',summary)
        if render: st.caption('異常案件數：同一案件同一塗層同類異常只計一次；各階段＝異常案件數／該塗層可判定案件數；—表示無可判定案件；pp為百分點（後−前），負值表示下降。未記錄不等於無異常。')
        if render and use_phases:
            st.caption('各階段總案件：'+'；'.join(f'{p} {int(chart_g["改善階段"].eq(p).sum())}件' for p in phases))
        if use_phases and not rt.empty:
            show_fig(chart_type+' 面漆與底漆改善前後異常發生率',fault_compare_fig(rt,None,phases))
        if not primary[primary['試塗序次'].notna()].empty:
            show_fig(chart_type+' 面漆與底漆異常 Pareto',fault_pareto_fig(primary))
        if render:
            missing=int(primary['試塗序次'].isna().sum())
            st.caption(f'Pareto分母為面漆與底漆已辨識試塗次序的異常次數；同事件同次序同層同類去重。次序未明異常紀錄 {missing} 筆仍納入上方案件統計，不當成已確認逐次發生次數。')
        # Preserve all layers and evidence for audit and Excel, not additional main tables.
        cols=[DATE,'訂單號碼','訂單類型','PASS類別','試塗序次','異常塗層','塗料代碼','塗料批號','異常內容','改善階段','事件編號','原始列號','判定依據','試塗結果']
        detail_table=full[cols].sort_values([DATE,'事件編號','試塗序次'])
        tables['試塗異常明細表']=detail_table
        for typ,g2 in g.groupby('訂單類型'):
            _,audit_rt=task5_summary(g2,faults,assess,phases if use_phases else [])
            tables[typ+' 異常發生率稽核']=audit_rt
        if render:
            with st.expander('異常明細與原始紀錄（需要時查閱）',expanded=False):
                st.caption('含背底漆、背面漆、製程及未確認塗層；不納入上方面漆與底漆主圖表。')
                st.dataframe(fc[cols].sort_values([DATE,'事件編號','試塗序次']),hide_index=True,use_container_width=True)
        tables['停機時間最長TOP10']=chart_g.nlargest(10,MIN)[[DATE,'訂單號碼','訂單類型','PASS類別','底漆代碼','面漆代碼','試塗次數',MIN,'異常標籤','確認事項',REMARK]]
    tasks={pages[1]:task2,pages[2]:task3,pages[3]:task4,pages[4]:task5}
    if page in tasks:
        tasks[page]()
    if page!=pages[5]:
        return
    st.header('分析結果輸出')
    settings=f'{APP_VERSION}；工作表 {sheet}；資料來源 {source_mode}；43CP；整體期間 {overall}；訂單類型 {order_type}；圖表訂單類型 {chart_type}；單次及再試次數合理推定自動納入；改善期間設定 {ready and valid}；'+('；'.join(f'{p}: {w}' for p,w in zip(phases,windows)) if ready and valid else '未設定完整改善日期')
    st.caption('Excel包含各Task完整統計表；Word包含主要表格及圖表，過長表格截取前35筆。圖表PNG可按各圖右上角相機圖示下載。')
    # Cache report per current filtered data/settings to avoid stale downloads.
    signature=hashlib.sha256((key+settings+d.to_json(date_format='iso',force_ascii=False)+str(field)+str(min_n)+str(period)+str(pass_sel)+str(only)+str(primer)+str(top)+str(orderq)).encode()).hexdigest()
    if st.button('產生Excel與Word報告',type='primary'):
        with st.spinner('建立報告…'):
            # Collect all analysis tasks, not just the currently selected page.
            render=False
            for run_task in tasks.values(): run_task()
            st.session_state['excel_report']=(signature,excel_bytes(tables)); st.session_state['word_report']=(signature,word_bytes(tables,figures,settings))
    for sk,lab,name,mime in [('excel_report','下載Excel報告','43CP_PVF_Analysis.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),('word_report','下載Word報告','43CP_PVF_Analysis.docx','application/vnd.openxmlformats-officedocument.wordprocessingml.document')]:
        if sk in st.session_state and st.session_state[sk][0]==signature: st.download_button(lab,st.session_state[sk][1],name,mime=mime)

if __name__=='__main__': main()
