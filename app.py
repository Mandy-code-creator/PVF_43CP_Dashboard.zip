# -*- coding: utf-8 -*-
"""43CP PVF Task 1: trial-level quality analysis. Launch: streamlit run app.py."""

import re, io, unicodedata, hashlib, json, datetime as dt


import numpy as np


import pandas as pd


APP_VERSION='Task1–5 V46.0'


REMARK='產線備註說明'; DATE='生產日期'; MIN='停機時間(分)'


REMARK='產線備註說明'; DATE='生產日期'; MIN='停機時間(分)'


REMARK='產線備註說明'; DATE='生產日期'; MIN='停機時間(分)'


NORMAL='一般訂單'; MULTI='多PASS訂單'; UNKNOWN='未確認'


NORMAL='一般訂單'; MULTI='多PASS訂單'; UNKNOWN='未確認'


NORMAL='一般訂單'; MULTI='多PASS訂單'; UNKNOWN='未確認'


A='改善前'; B='改善後'; C='全面改善後'


A='改善前'; B='改善後'; C='全面改善後'


REQUIRED=['線別',DATE,MIN,REMARK]


CN={'一':1,'二':2,'兩':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10}


NUM=r'[一二兩三四五六七八九十]|\d{1,2}'


ORD=re.compile(rf'第\s*({NUM})\s*次|(?<![A-Z0-9])試(?:塗)?\s*([1-9]\d?)\s*(?=[:：(（\s])',re.I)


ORDER=re.compile(r'訂單\s*(?:[（(][^()（）\n]{0,50}[)）])?\s*[:：]?\s*([A-Z][0-9][A-Z0-9]{6,13})\b',re.I)


PAINT=re.compile(r'((?:PN[A-Z0-9]{7}|TSB[A-Z0-9]{6}))(?![A-Z0-9])',re.I)


PRIMER=re.compile(r'(?<!背)(?:正面底漆|正底漆|面底漆|面底|正底|(?<![背面])底漆)\s*[:：]?\s*([A-Z]{2,5}[A-Z0-9]{4,9}|\d[A-Z0-9]{3})\b',re.I)


CONT=re.compile(r'承上(?:一)?頁|承上[一前]班|接續上[一前]班|承接上[一前]班|續上(?:一)?頁|承前(?:一)?頁')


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


MEASUREMENT_TOKEN=re.compile(r'\d+(?:\.\d+)?\s*(?:UM|[Μµμ]M|MM|CM|GU|NM|M)(?![A-Z0-9])',re.I)


def valid_material_code(value):
    code=norm(value).upper()
    return bool(code and not MEASUREMENT_TOKEN.fullmatch(code) and not re.fullmatch(r'\d+(?:\.\d+)?',code))


MATERIAL_LABEL=re.compile(r'(背面底漆|背底漆|背底|背面漆|背漆|正面底漆|正面底|正底漆|面底漆|面底|正底|底漆|正面漆|面漆|正面|背面)\s*[:：]?\s*(?:[A-Z]?\d{2})?$',re.I)


LABELLED_FULL=re.compile(r'(?:背面底漆|背底漆|背底|背面漆|背漆|正面底漆|正面底|正底漆|面底漆|面底|正底|底漆|正面漆|面漆|正面|背面)\s*[:：]?\s*((?:PS[A-Z0-9]{7}|PN[A-Z0-9]{7}|TSB[A-Z0-9]{6}))(?![A-Z0-9])',re.I)


def material_mentions(t):
    spans={(m.start(1),m.end(1)):m.group(1).upper() for m in PAINT.finditer(t)}
    spans.update({(m.start(1),m.end(1)):m.group(1).upper() for m in LABELLED_FULL.finditer(t)})
    raw=[]
    for (start,end),code in sorted(spans.items()):
        if not valid_material_code(code): continue
        lab=MATERIAL_LABEL.search(t[max(0,start-28):start])
        raw.append((start,end,code,layer_name(lab.group(1)) if lab else None))
    explicit={}
    for _,_,code,lay in raw:
        if lay: explicit.setdefault(code,set()).add(lay)
    out=[]; seen={}
    for i,(start,end,code,lay) in enumerate(raw):
        if lay is None:
            if len(explicit.get(code,set()))==1: lay=next(iter(explicit[code]))
            elif code in seen: lay=seen[code]
            # A known primer family with direct primer-quality evidence is not an unspecified top coat.
            elif code.startswith('PNBP') and re.search(r'正底漆(?:總)?膜厚|正底漆表面|面底漆表面|面底漆(?:總)?膜厚',t): lay='底漆'
            elif i==0: lay='面漆'
            elif code.startswith('PNBP'): lay='底漆'
        if lay: seen[code]=lay
        out.append((start,end,code,lay))
    return out


def paint_codes(t):
    mentions=material_mentions(t)
    primers=[code for _,_,code,lay in mentions if lay=='底漆']
    tops=list(dict.fromkeys(code for _,_,code,lay in mentions if lay=='面漆'))
    if not primers:
        p=next((m for m in PRIMER.finditer(t) if valid_material_code(m.group(1))),None)
        if p: primers.append(p.group(1).upper())
    return (primers[0] if primers else ''),' / '.join(tops)


HISTORICAL_TRIAL=re.compile(r'(?:\d{1,2}\s*[/月]\s*\d{1,2}\s*日?\s*|(?:前次|上次|先前|之前)\s*)試塗[^,，。;；\n()（）]{0,100}?(?:退料|退漆|暫緩投產)(?=\s*(?:[,，。;；\n()（）/]|$))',re.I)


def current_trial_text(t):
    return HISTORICAL_TRIAL.sub('',t)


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
                if len(set(x.upper() for x in statuses))==1 and not (statuses[0].upper()=='OK' and re.search(r'MEK',par.group(1),re.I)): result=statuses[0].upper()
        if not result and re.search(r'膜厚(?:過高|過低|不足)|色差(?:過大|超規)|表面(?:樣態|品質)(?:不佳|NG)',head,re.I) and RETRY.search(head): result='NG'
        out.append((n,result,m.start()))
    if len(out)>=3:
        first=out[0]; later=out[1:]
        # 第六次試塗結果:OK in a header is not a sixth measurement before 試1..試4.
        head=t[first[2]:later[0][2]]
        if re.match(r'第\s*(?:'+NUM+r')\s*次\s*試塗結果',head,re.I) and len({n for n,_,_ in later})>=2 and first[0]>later[0][0] and not measured(head):
            out=later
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
    t=re.sub(r'(?:上限|下限|規範|標準)\s*E\s*[:=]\s*\d+(?:\.\d+)?', '',t,flags=re.I)
    e_count=len(re.findall(r'(?<![A-Z])E\s*[:=]',t,re.I))
    if e_count<=1: return True
    if e_count!=2: return False
    front=bool(re.search(r'正面(?:漆)?(?:總)?膜厚|正面\s*(?:色差\s*)?E\s*[:=]|正面\s*\n',t,re.I))
    back=bool(re.search(r'背(?:面|底漆)(?:總)?膜厚|背面\s*(?:色差\s*)?E\s*[:=]|背面\s*\n',t,re.I))
    return front and back


PRODUCTION_ORD=re.compile(rf'(?:以|依|採用)\s*第\s*({NUM})\s*次\s*(?:試塗)?\s*(?:之|的)?條件\s*(?:正式|正常)?(?:投產|生產)',re.I)


PRODUCTION_OK=re.compile(r'確認後(?:可|即|正常)?(?:投產|生產)|(?:指示|決定|通知)(?:以[^\n。；]{0,30}條件)?\s*(?:正常|正式|直接|繼續)?(?:投產|生產)|(?:試塗|試製)(?:合格|OK)[，,。； ]*(?:可|開始|正式)?(?:投產|生產)',re.I)


RETURN=re.compile(r'暫時退料|退料暫|退料[。.,， ]*(?:$|擇日|結束|換色)|(?:決定|指示|通知|辦理|直接|油漆|塗料)(?:暫時)?退料|退料(?:不|暫不)投產|NG[，,/ ]*退料|留板退料',re.I)


NO_PRODUCTION=re.compile(r'暫緩投產|暫不投產|不予投產|不投產|停止試塗|取消生產|不再試塗|試塗失敗',re.I)


SPECIAL_PRODUCTION=re.compile(r'(?:客戶|業主|客方|客人)[^\n。；]{0,35}(?:同意|允許|接受)[^\n。；]{0,16}(?:投產|生產)|特採|特別放行',re.I)


FINAL_HEADER_RE=re.compile(r'(?:最終試塗結果|試塗最終結果)\s*[:：]?\s*OK(?![A-Z])[^\n)）]*',re.I)
FINAL_DEVIATION_RE=re.compile(r'(?:色差|膜厚|光澤|表面(?:樣態|品質)|MEK|物性)[^,，。；;\n/]{0,22}?(?:不符|不合格|超規|過大|過低|過高|不足|不佳|不良|NG)',re.I)
FINAL_RELEASE_RULE='最終異常同意投產（品質NG）'

def final_release_headers(text):
    """Explicit final OK is a release, not conformance, when the same summary states a defect."""
    return [m.group() for m in FINAL_HEADER_RE.finditer(norm(text))
            if FINAL_DEVIATION_RE.search(m.group()) and APPROVAL.search(m.group())
            and not NO_PRODUCTION.search(m.group()) and not RETURN.search(m.group())]

def outcome(ts, lasttext, obs, explicit, plain, hard_closed, pending):
    """Return final result, production disposition, evidence, selected trial and closure.
    Unknown observations remain unknown. An all-NG inference requires a closed event.
    """
    # Ignore prior-return dates in trial headers (e.g. PVF/6月24日NG退).
    current=re.sub(r'試塗\s*\([^)]*\)', '', current_trial_text(lasttext), flags=re.I)
    nmax=max(obs,default=0)
    picked=list(PRODUCTION_ORD.finditer(ts)); chosen=number(picked[-1].group(1)) if picked else 0
    # Generic result is an event summary; explicit final takes precedence.
    summary=explicit or plain
    production=bool(picked or PRODUCTION_OK.search(current))
    special=bool(SPECIAL_PRODUCTION.search(current) or final_release_headers(ts))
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
    if special: return '特採','特採投產',FINAL_RELEASE_RULE if final_release_headers(ts) else '客戶同意或特採放行',chosen,True
    if summary=='OK': return 'OK','可投產','試塗結果明示OK'+(f'；採用第{chosen}次條件' if chosen else ''),chosen,True
    if production: return 'OK','可投產','依生產指示推定OK'+(f'；採用第{chosen}次條件' if chosen else ''),chosen,True
    if all_ng and not pending and (hard_closed or stopped or summary=='NG'):
        return 'NG','推定退料','各次皆NG且試塗已結束；依現場規則推定退料',0,True
    if summary=='NG' and not pending: return 'NG','不投產','試塗結果明示NG；退料未明示',0,True
    if stopped: return 'NG','不投產','備註明示停止或不投產',0,True
    if last=='OK' and not pending: return 'OK','可投產','末次試塗明示OK',nmax,True
    return '',UNKNOWN,'尚無足夠結束/投產證據',0,False


BATCH=re.compile(r'(?<![A-Z0-9])(?:N\d{3}[-－][A-Z0-9]{2,8}|N\d{6}|[A-Z]\d{8,12})(?![A-Z0-9])',re.I)


STOP=re.compile(r'暫時退料|退料暫|退料[。.,， ]*(?:$|擇日)|暫緩投產|暫不投產|退料換色|退料結束|試塗結束|PVF製程結束|正式生產')


CHANGE=re.compile(r'換[一二三四五六七八九十\d]*料|換色|更換顏色|清洗漆盤|製程結束')


RETRY=re.compile(r'再試(?:塗|一次)|再試一次|重新試塗|再取板|重試')


def infer_retry_count(lasttext, obs, final, terminal, chosen, flags):
    nmax=max(obs,default=0)
    if not nmax or not terminal or (final!='OK' and not (final=='特採' and final_release_headers(lasttext))) or obs[nmax].get('res')!='NG': return None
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


def normalize_batch_code(value):
    b=norm(value).upper().replace('－','-')
    if re.fullmatch(r'N\d{6}',b): b=b[:4]+'-'+b[4:]
    return b

def batch_ids(t):
    # Only batch-like tokens in a labelled batch context (or standalone N-series batch).
    out=[]
    for m in BATCH.finditer(t):
        before=t[max(0,m.start()-36):m.start()]
        if re.fullmatch(r'N\d{6}',m.group(),re.I) and not re.search(r'批號|BATCH',before,re.I): continue
        if m.group().upper().startswith('N') or re.search(r'批號|BATCH',before,re.I):
            out.append(normalize_batch_code(m.group()))
    return list(dict.fromkeys(out))


def batch_pairs(t):
    # Pair with nearest preceding paint code, never broadcast backside batches to front paint.
    codes=list(PAINT.finditer(t)); out=[]
    for m in BATCH.finditer(t):
        b=normalize_batch_code(m.group())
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


HANDOVER_ONLY=re.compile(r'交接[^。；\n]{0,18}(?:試覆塗|試塗)|交班[^。；\n]{0,18}試塗|待下股試塗')


END_SWITCH=re.compile(r'換色生產後續訂單|換色生產下一(?:筆|個)?訂單')


FOLLOWUP=re.compile(r'後續試塗|再試(?:塗|一次)|再試塗確認')


def measured(t):
    return bool(re.search(r'(?<![A-Z])E\s*[:=]|(?:總)?膜厚\s*[:=]?\s*\d+(?:\.\d+)?\s*(?:um|/)|光澤\s*[:=]?\s*\d',t,re.I))


def pure_handover(t):
    return bool(HANDOVER_ONLY.search(t) and not measured(t) and not any(generic_result(t)) and not markers(t))


def actual_attempts(event):
    """Row-level evidence map; explicit ordinal wins, front/back and N/S are one row-level attempt."""
    obs=event['obs']; mapping={}; synthetic=[]; last=0
    for r in event['rows']:
        t=r[REMARK]; marks=markers(t); f,g=generic_result(t)
        if r.get('_handover') or pure_handover(t): continue
        if marks:
            last=max(last,max(n for n,_,_ in marks)); continue
        if measured(t) and (g or f or (len(event['rows'])==1 and event['order'] and re.search(r'試塗|試覆塗',t) and not FOLLOWUP.search(t))) and single_measurement_set(t):
            n=last+1
            # An unnumbered result before a later explicit ordinal is only assignable if the ordinal leaves space.
            if n in obs: continue
            mapping[r['原始列號']]=n; synthetic.append(n); obs[n]={'res':g or f,'text':[f"Excel列{r['原始列號']}："+t],'inferred':True}; last=n
    return mapping,synthetic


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
        t=r[REMARK]; order_match=ORDER.search(t) or re.search(r'首投\s*\(PVF\)\s*[:：]\s*([A-Z][0-9][A-Z0-9]{6,13})\b',t,re.I); order=order_match.group(1).upper() if order_match else ''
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
        # A quality inspection/recap is not another physical trial. Keep source row in audit.
        if not trial_kind and re.search(r'品質異常之缺陷確認|品質檢驗停機看板',norm(r['停機代號說明'])):
            if evidence:
                candidates.append({**{k:r.get(k) for k in ['原始列號',DATE,MIN,REMARK]},'PVF判定依據':' / '.join(evidence),'判定':'品質檢驗／試塗摘要，非新增試塗；保留供核對'})
            continue
        is_scope=bool(evidence and not other and (trial_text or (trial_kind and (mark or fr or plain))))
        gap=None
        if active and pd.notna(r[DATE]) and pd.notna(active['last_date']) and pd.notna(r['_clock']) and pd.notna(active['last_clock']):
            gap=(r[DATE]-active['last_date']).days*1440+float(r['_clock'])-float(active['last_clock'])
        ns=[n for n,_,_ in mark]; lastmax=max(active['obs'],default=0) if active else 0
        same_paint=bool(active and top and active['top'] and top==active['top'])
        same_batch=bool(active and front_batches and active['batches'] and front_batches==active.get('last_batches',active['batches']))
        same_order=bool(active and order and order==active['order'])
        compatible=bool(active and (not order or not active['order'] or same_order) and (not pno or not active['pass'] or pno==active['pass']) and (not top or not active['top'] or same_paint) and (not front_batches or not active['batches'] or same_batch))
        sequential=bool(ns and min(ns)>1 and min(ns)==lastmax+1 and (same_paint or same_batch or same_order or (cont and compatible and gap is not None and 0<=gap<=180)))
        handover=bool(trial_kind and (pure_handover(t) or (cont and re.search(r'交接|交班',t) and not ns and not fr and not plain)))
        # Different activity or a clear material change terminates the link, not the next row's trial.
        if active and not trial_kind and CHANGE.search(norm(r['停機代號說明'])) and not cont: active=None; compatible=False
        observed=bool(mark or fr or plain or handover)
        link=bool(active and compatible and gap is not None and 0<=gap<=180 and trial_kind and observed and not other and not active['hard_closed'] and not (1 in ns) and (sequential or (cont and (not ns or min(ns)>lastmax or (min(ns)==lastmax and same_batch)))) and (not active['closed'] or sequential or (cont and (same_batch or same_paint or same_order))))
        # R18: PASS is a process step, not a new trial episode when the sequence continues.
        # Both order and front paint must match. Require a close, same-day actual trial,
        # plus an explicit next ordinal or a documented planned change to this PASS.
        cross_pass_inferred=False
        if (not link and active and trial_kind and not other and same_order and same_paint
                and pno and active.get('last_pass',active['pass']) and pno!=active.get('last_pass',active['pass'])
                and r[DATE]==active['last_date'] and not active['hard_closed']
                and (not front_batches or not active['batches'] or same_batch)
                and measured(t) and active['rows'] and lastmax>=1):
            prev=active['rows'][-1]; prev_end=prev['_end']
            prev_t=prev[REMARK]
            target=re.search(r'後續試塗[^。；\n]{0,35}第\s*('+NUM+r')\s*PASS',prev_t,re.I)
            planned=bool(target and str(number(target.group(1)))==pno)
            adjacent=bool(pd.notna(prev_end) and pd.notna(r['_clock']) and 0<=r['_clock']-prev_end<=180)
            not_released=not bool(SPECIAL_PRODUCTION.search(prev_t) and not FOLLOWUP.search(prev_t))
            if adjacent and not_released and ((ns and min(ns)==lastmax+1) or (not ns and planned and (plain or fr) and single_measurement_set(t))):
                if not ns:
                    mark=[(lastmax+1,plain or fr,0)]; ns=[lastmax+1]; cross_pass_inferred=True
                link=True
                active['flags'].add('R18同訂單同面漆跨PASS連續試塗，依實際序次合併')
        # R16: explicit continuation can change paint batch within a trial episode.
        # Require the same paint, sequential actual ordinal, same date/PASS/order scope,
        # an immediately preceding retry instruction, and no intervening change/closure.
        batch_change_link=False
        if (not link and active and trial_kind and not other and cont and same_paint
                and front_batches and active['batches'] and not same_batch
                and (not order or not active['order'] or same_order)
                and (not pno or not active['pass'] or pno==active['pass'])
                and r[DATE]==active['last_date'] and gap is not None and 0<=gap<=180
                and ns and min(ns)==lastmax+1 and lastmax>=1
                and not active['hard_closed'] and not active['closed']
                and RETRY.search(active['rows'][-1][REMARK])):
            link=True; batch_change_link=True
            active['flags'].add('R16承上頁連續試塗，批號變更：'+ ' / '.join(sorted(active['batches']))+' → '+' / '.join(sorted(front_batches)))
        # R18: continuation after inspection/equipment work, where the source still explicitly says 承上頁.
        # Same paint and compatible order/PASS/batch are all required; a batch match alone is never sufficient.
        if not link and trial_kind and not other and cont and top and mark and measured(t):
            prior=events[-1] if events else None
            if prior and prior['top']==top and prior['last_date']==r[DATE] and (not order or order==prior['order']) and (not pno or not prior['pass'] or pno==prior['pass']) and front_batches and front_batches==prior.get('last_batches',prior['batches']) and not prior['hard_closed']:
                prev_end=prior['rows'][-1]['_end']; prev_ord=max(prior['obs'],default=0)
                if pd.notna(prev_end) and pd.notna(r['_clock']) and 0<=r['_clock']-prev_end<=180 and prev_ord and prev_ord+1 in ns:
                    # A single measurement with conflicting summary/body ordinal is one attempt, not two.
                    if len(set(ns))>1 and single_measurement_set(t) and set(ns)=={prev_ord,prev_ord+1}:
                        mark=[m for m in mark if m[0]==prev_ord+1]; ns=[m[0] for m in mark]
                        prior['flags'].add('R18同筆試塗標題與內文序次不同；單組量測依連續次序計一次，請核對')
                    if min(ns)==prev_ord+1:
                        active=prior; link=True; active['flags'].add('R18同塗料同批號承上頁，依前次結束時間連結')
        # A pure handover links only to the immediate compatible actual trial (same date/material, <=180 min).
        if not link and active and compatible and gap is not None and 0<=gap<=180 and trial_kind and observed and not other and active['rows'] and pure_handover(active['rows'][-1][REMARK]):
            link=True
        # Explicit planned follow-up of the same PASS may span an intervening other PASS.
        # Require same date/order/paint, unnumbered independent measurements, and no intervening same-PASS event.
        if not link and trial_kind and not other and order and pno and not ns and plain and measured(t):
            previous=next((v for v in reversed(events) if v['order']==order and v['pass']==pno),None)
            if previous and previous['last_date']==r[DATE] and previous['top']==top and not previous['hard_closed'] and not previous['obs'] and previous['plain']=='OK' and FOLLOWUP.search(previous['rows'][-1][REMARK]) and measured(previous['rows'][-1][REMARK]) and (not front_batches or not previous['batches'] or front_batches==previous['batches']):
                between=events[events.index(previous)+1:]
                if between and all(v['order']==order and v['pass'] and v['pass']!=pno for v in between):
                    active=previous; link=True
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
        if pno:
            active.setdefault('passes',set()).add(pno); active['last_pass']=pno
        active['multi']|=multi; active['batches'].update(front_batches); active['evidence'].update(evidence)
        if front_batches: active['last_batches']=set(front_batches)
        if changed=='是': active['changed']='是'; active['actual']=actual
        if re.search(r'改回第一PASS|試塗2PASS的第一PASS',t,re.I) and active['actual']=='單PASS': active['actual']='多/單PASS混合'; active['changed']='是'; active['multi']=True
        if not active['primer']: active['primer']=p
        elif p and p!=active['primer']: active['flags'].add('底漆代碼不一致')
        if not active['top']: active['top']=top
        active['rows'].append({**r,'_handover':handover}); active['last_date']=r[DATE]; active['last_clock']=r['_clock']
        all_positions=sorted({p for _,_,p in markers(t)}|{p for _,_,p in mark})
        for n,res,pos in mark:
            next_pos=next((p for p in all_positions if p>pos),len(t))
            old=active['obs'].get(n,{'res':'','text':[]})
            if old['res'] and res and old['res']!=res: active['flags'].add(f'第{n}次結果衝突'); old['res']=''
            elif res: old['res']=res
            heading=t[pos:].split('\n',1)[0]
            if res=='NG' and not re.search(r'(?<![A-Z])NG(?![A-Z])',heading,re.I) and RETRY.search(heading): old['inferred']=True
            if cross_pass_inferred: old['inferred']=True
            old['text'].append(f"Excel列{r['原始列號']}："+t[pos:next_pos]); active['obs'][n]=old
        if fr: active['final']=fr
        if plain: active['plain']=plain
        current_t=current_trial_text(t); active['hard_closed']=bool(STOP.search(current_t) or RETURN.search(current_t) or NO_PRODUCTION.search(current_t) or END_SWITCH.search(current_t)); active['closed']=bool(active['hard_closed'] or (mark and mark[-1][1]=='OK'))
        rows.append({'事件編號':active['id'],'原始列號':r['原始列號'],'工作表':source_sheet,'Source_File':r.get('Source_File',''),DATE:r[DATE],'開始時間':norm(r['開始時間']),'結束時間':norm(r['結束時間']),MIN:r[MIN],'計入試塗停機':not handover,'停機代號說明':r['停機代號說明'],REMARK:t,'PVF判定依據':' / '.join(evidence),'批號比對來源列號':', '.join(refs),'連結方式':('R16承上頁連續試塗（批號變更）' if batch_change_link else '試塗交接' if handover else '次序/批號/代碼及時間相符' if link else '新事件候選')})
    # Order-level classification before analysis filters; ambiguous route changes marked, not guessed.
    multi_orders={e['order'] for e in events if e['order'] and e['multi']}
    result=[]; detail=[]
    for e in events:
        ts='\n\n'.join(r[REMARK] for r in e['rows']); obs=e['obs']; flags=e['flags']; nmax=max(obs,default=0)
        order_type=MULTI if e['multi'] or (e['order'] and e['order'] in multi_orders) else NORMAL
        if not e['order']: flags.add('訂單號碼未確認')
        if order_type==MULTI and not e['pass'] and e['actual']!='單PASS': flags.add('PASS序號未確認')
        if not e['top']: flags.add('面漆代碼未確認')
        reviewed_r13=any('R13人工審議' in f for f in flags)
        if reviewed_r13:
            # The header also contains a specification E:2.5, not a separate trial.
            rr=e['rows'][-1]; obs[2]={'res':'NG','text':[f"Excel列{rr['原始列號']}："+rr[REMARK]],'inferred':True}; nmax=2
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
            elif not obs[chosen]['res']: obs[chosen]['res']='OK'; obs[chosen]['inferred']=True; obs[chosen]['selected_ok']=True
        if chosen and chosen not in obs: flags.add('採用次序無實測紀錄，請核對')
        first=obs.get(1,{}).get('res','')
        explicit_total=re.search(r'試塗\s*(?:共|合計)\s*('+NUM+r')\s*次|(?:共|合計)試塗\s*('+NUM+r')\s*次',ts)
        retry_count=infer_retry_count(lasttext,obs,final,terminal,chosen,flags)
        if explicit_total:
            k=number(explicit_total.group(1) or explicit_total.group(2))
            if k>=nmax: n=float(k); basis=explicit_total.group()
        elif retry_count is not None:
            suggested=float(retry_count); lower=suggested; method='合理推定'; basis=f'第{nmax}次NG＋調整再試＋本筆'+('最終異常同意投產' if final_release_headers(lasttext) else '試塗結果OK')+f'；未見額外試塗，推定第{retry_count}次；自動納入統計'
        elif nmax and terminal and not (pending and (not final or (final=='OK' and obs[nmax].get('res')=='NG' and not chosen))) and (not chosen or chosen<=nmax):
            n=float(nmax); basis=f'最高明示試塗序次：第{nmax}次；'+('退料/結束' if e['hard_closed'] else '有結束結果')
        elif (not nmax and not e['final'] and len(e['rows'])==1 and terminal
              and (e['plain']=='OK' or (e['plain']=='NG' and production=='退料'))
              and not RETRY.search(ts) and not re.search(r'後續試塗|再次試塗|多次試塗|反覆試塗|重複試塗',ts)
              and single_measurement_set(ts)):
            suggested=1.; lower=1.; inferred_first=e['plain']; method='合理推定'; basis='單筆試塗結果及量測（含正背面），未見再試；自動納入統計'
        elif nmax: basis=f'已記錄第{nmax}次，未能確認結束/總次數'
        # V30: actual observed count is not contingent on OK/NG or production closure.
        # Keep previously agreed retry inference; only fill unresolved counts from evidence.
        if pd.isna(n) and pd.isna(suggested):
            mapping,synthetic=actual_attempts(e); nmax=max(obs,default=0)
            if nmax and set(obs)==set(range(1,nmax+1)) and not any('次結果衝突' in f for f in flags):
                suggested=float(nmax); lower=suggested; method='合理推定'; basis='依實際試塗紀錄；已搜尋資料範圍，無可連結後續紀錄；不將再試指示計次'
                first=obs.get(1,{}).get('res',''); inferred_first=first
                latest=obs[nmax].get('res','')
                # Latest measured ordinal outranks an earlier generic summary.
                if END_SWITCH.search(lasttext): final='NG'; production='推定退料'; final_basis='換色生產後續訂單；依現場規則推定退料及NG'
                elif RETURN.search(current_trial_text(lasttext)): final='NG'; production='退料'; final_basis='備註明示留板/退料'
                elif NO_PRODUCTION.search(current_trial_text(lasttext)): final=latest or 'NG'; production='暫緩投產' if '暫緩投產' in lasttext else '不投產'; final_basis='末次紀錄及生產指示'
                elif latest=='NG' and pending and not (e['final'] or e['plain']):
                    final=''; production=UNKNOWN; final_basis='末次實際試塗NG且指示再試；無後續紀錄，最終結果待確認'
                    flags.add('最終結果待確認')
                elif latest:
                    final=latest; final_basis='最後實際試塗紀錄；未見後續'
                    if final=='OK': production='可投產' if PRODUCTION_OK.search(lasttext) or APPROVAL.search(lasttext) else UNKNOWN
                    else: production=UNKNOWN
                if final: flags.discard('最終結果待確認')
                if END_SWITCH.search(lasttext): flags.add('首次NG及最終退料/NG依紀錄推定')
                for f in list(flags):
                    if '矛盾' in f and (latest or END_SWITCH.search(lasttext)): flags.discard(f)
                if not synthetic: n=suggested; suggested=np.nan; method='明確紀錄'; basis='明示試塗序次及量測；無可連結後續紀錄'
            # Production recoat after a different initial trial remains unresolved as agreed.
            if e['order'] and any(v is not e and v['order']==e['order'] and v['top']==e['top'] and v['date']==e['date'] and ((nmax<=1 and RETRY.search(ts) and re.search(r'因生產時.*(?:刮傷|缺陷).*再覆塗',v['rows'][0][REMARK])) or (re.search(r'因生產時.*(?:刮傷|缺陷).*再覆塗',ts) and max(v['obs'],default=0)<=1 and RETRY.search(v['rows'][0][REMARK]))) for v in events):
                n=np.nan; suggested=np.nan; method='待確認'; basis='原試塗與生產異常覆塗之事件歸屬待確認'; flags.add('試塗次數待確認')
                if '暫緩投產' in lasttext: production='暫緩投產'
                elif RETRY.search(lasttext): final=''; final_basis='原試塗與後續覆塗歸屬待確認'; flags.add('最終結果待確認')
        if reviewed_r13 and nmax==2:
            n=np.nan; suggested=2.; lower=2.; method='合理推定'; basis='R13人工審議：同日同訂單同批號，兩筆實際試塗；後續覆塗納入同事件'; first='NG'; final='NG'; production='暫緩投產'; final_basis='末筆試塗NG及暫緩投產'; flags.discard('最終結果待確認')
        # Preserve source row-to-attempt association for fault frequency (including unnumbered actual trials).
        for rr in rows:
            if rr['事件編號']==e['id']:
                inferred_n=next((k for k,v in obs.items() if v.get('inferred') and any(t.startswith(f"Excel列{rr['原始列號']}：") for t in v['text']) and not markers(rr[REMARK])),None)
                rr['推定試塗序次']=inferred_n
        if first=='NG' and final=='OK' and (pd.isna(lower) or lower<2): lower=2.; basis+='；首試NG、最終OK，至少2次'
        if pd.notna(n):
            if pd.notna(lower) and n<lower: n=np.nan; flags.add('次數與結果矛盾')
            else: lower=n; method='明確紀錄'; flags.discard('試塗次數待確認')
        if not nmax and (e['plain'] or e['final']) and pd.isna(lower): lower=1.
        if pd.isna(n): flags.add('試塗次數待確認')
        if not first: flags.add('首次結果待確認')
        else: flags.discard('首次結果待確認')
        # A nonterminal ordinal NG is an observation, not a final result.
        # Final result determined above; retry wording alone is not a terminal decision.
        # Generic OK alone is not automatically first-pass OK. A deviation with acceptance is distinct.
        # Earlier NG is not evidence of a final concession when an explicit OK and selected trial exist.
        special=bool(production=='特採投產' or (APPROVAL.search(ts) and DEVIATION.search(ts) and not (final=='OK' and chosen)))
        if special and not END_SWITCH.search(lasttext) and not (first=='OK' and nmax>=2 and final=='NG' and obs.get(nmax,{}).get('res')=='NG'):
            if not final_release_headers(ts): flags.add('特採/條件放行待核對')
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
        # R19: raw ordinal is a label, NOT a count for a fragment beginning at 第3次 etc.
        # Count observed distinct ordinals once; keep original source ordinal in details and links.
        # Do not manufacture missing attempts in a PASS/episode that starts mid-sequence.
        raw_ordinals=sorted(obs)
        ordinal_map={k:k for k in raw_ordinals}
        if raw_ordinals and raw_ordinals[0]>1 and not explicit_total:
            ordinal_map={k:i+1 for i,k in enumerate(raw_ordinals)}
            n=float(len(raw_ordinals)); lower=n; suggested=np.nan; method='合理推定'
            basis='R19原始次序'+','.join(map(str,raw_ordinals))+'；僅計本事件實際不重複試塗紀錄，不補計前段次序'
            first=obs[raw_ordinals[0]].get('res',''); inferred_first=first
            flags.discard('試塗次數待確認'); flags.discard('首次結果待確認')
            if not first: flags.add('首次結果待確認')
            flags.add('原始試塗序次非1開始；依本事件實際紀錄計次，原始次序保留')
            chosen=ordinal_map.get(chosen,0)
        for rr in rows:
            if rr['事件編號']==e['id']:
                rr['原始次序對照']=json.dumps(ordinal_map,ensure_ascii=False)
                if pd.notna(rr.get('推定試塗序次')):
                    rr['推定試塗序次']=ordinal_map.get(rr['推定試塗序次'],rr['推定試塗序次'])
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
        tags=[k for k,v in REASONS.items() if re.search(v,current_trial_text(ts),re.I)]
        reason=' / '.join(tags)
        repeat='是' if (pd.notna(lower) and lower>=2) or (pd.notna(n) and n>=2) else ('否' if n==1 else UNKNOWN)
        result.append({'事件編號':e['id'],DATE:e['date'],'線別':'43CP','訂單號碼':e['order'],'訂單類型':order_type,'PASS類別':('跨PASS ('+' / '.join('第'+x+'PASS' for x in sorted(e['passes']))+')') if len(e.get('passes',set()))>1 else ('第'+e['pass']+'PASS') if e['pass'] else ('單PASS' if e['actual']=='單PASS' else 'PASS待確認' if order_type==MULTI else '一般'), '底漆代碼':e['primer'],'面漆代碼':e['top'],'塗料批號':' / '.join(sorted(e['batches'])),'PVF判定依據':' / '.join(sorted(e['evidence'])),'實際試塗方式':e['actual'],'PASS變更':e['changed'],'試塗次數':n,'推定試塗次數':suggested,'推定首次結果':inferred_first,'次數判定方式':method,'次數判定依據':basis,'已知至少次數':lower,'首次試塗結果':first or UNKNOWN,'最終試塗結果':final or UNKNOWN,'生產判定':production,'最終結果判定依據':final_basis,'採用試塗次序':chosen or np.nan,'重複試塗':repeat,MIN:downtime,'異常標籤':reason,'主要異常':UNKNOWN,'調整方式':'','異常現象':'','異常原因':'','資料狀態':'待確認' if flags else '已確認','確認事項':'；'.join(sorted(flags)), '納入分析':True,'來源筆數':len(e['rows']),'原始列號':', '.join(str(r['原始列號']) for r in e['rows']),REMARK:ts})
        for k,v in sorted(obs.items()): detail.append({'事件編號':e['id'],'試塗序次':ordinal_map.get(k,k),'原始試塗序次':k,'紀錄結果':v['res'] or UNKNOWN,'結果判定方式':'依採用條件及最終OK推定' if v.get('selected_ok') else '依紀錄合理推定' if v.get('inferred') else ('明確紀錄' if v['res'] else '未註明'),'原始片段':'\n'.join(v['text'])})
    cols=['事件編號',DATE,'線別','訂單號碼','訂單類型','PASS類別','底漆代碼','面漆代碼','塗料批號','PVF判定依據','實際試塗方式','PASS變更','試塗次數','推定試塗次數','推定首次結果','次數判定方式','次數判定依據','已知至少次數','首次試塗結果','最終試塗結果','生產判定','最終結果判定依據','採用試塗次序','重複試塗',MIN,'異常標籤','主要異常','調整方式','異常現象','異常原因','資料狀態','確認事項','納入分析','來源筆數','原始列號',REMARK]
    # Public data and audit are scoped exclusively to PVF trial events.
    # Full 43CP rows and global batch index are internal lookup data only.
    links=pd.DataFrame(rows,columns=['事件編號','原始列號','工作表','Source_File',DATE,'開始時間','結束時間',MIN,'計入試塗停機','停機代號說明',REMARK,'PVF判定依據','批號比對來源列號','連結方式','推定試塗序次','原始次序對照'])
    candidate_df=pd.DataFrame(candidates,columns=['原始列號',DATE,MIN,REMARK,'PVF判定依據','判定'])
    candidate_df=candidate_df[candidate_df['PVF判定依據'].fillna('').ne('')].copy()
    used=links['PVF判定依據'].fillna('').str.split(' / ')
    audit={'PVF試塗案件數':len(result),'PVF試塗來源紀錄筆數':len(links),'PVF自動合併紀錄筆數':max(0,len(links)-len(result)), 'PVF待確認案件數':sum(r['資料狀態']=='待確認' for r in result),'PVF其他待核對試塗紀錄筆數':len(candidate_df),**{k+'辨識筆數':int(used.map(lambda x:k in x).sum()) for k in identified}}
    return pd.DataFrame(result,columns=cols),pd.DataFrame(detail,columns=['事件編號','試塗序次','原始試塗序次','紀錄結果','結果判定方式','原始片段']),links,candidate_df,audit


EVENT_MAIN_COLUMNS=['事件編號',DATE,'訂單號碼','訂單類型','PASS類別','底漆代碼','面漆代碼','塗料批號','試塗次數','首次試塗結果','最終試塗結果','生產判定',MIN,'異常標籤','資料狀態','確認事項','納入分析']


def trial_ledger(events, details, links):
    columns=['事件編號',DATE,'訂單號碼','訂單類型','PASS類別','改善階段','試塗序次','原始試塗序次','面漆代碼','本次面漆批號','試塗結果','結果依據','批號判定','原始列號','試塗證據','納入批號統計']
    out=[]
    for _,e in events.iterrows():
        eid=e['事件編號']; ds=details[details['事件編號'].eq(eid)]; ls=links[links['事件編號'].eq(eid)]
        count=pd.to_numeric(e['試塗次數'],errors='coerce')
        if pd.isna(count): continue
        for n in range(1,int(count)+1):
            q=ds[ds['試塗序次'].eq(n)]; fragments='\n'.join(q['原始片段'].astype(str)); refs=set(int(x) for x in re.findall(r'Excel列(\d+)：',fragments))
            matched=ls[ls['原始列號'].isin(refs)]
            if matched.empty and int(count)==1:
                actual=ls[ls[REMARK].map(lambda t: measured(t) and not pure_handover(t))]
                if len(actual)==1: matched=actual
            # Use source-row pairing, not the aggregate event batch or a previous job's batch.
            tops=set(norm(e['面漆代碼']).split(' / ')); pairs=set(); ambiguous=False
            for _,r in matched.iterrows():
                t=r[REMARK]; rt=set(paint_codes(t)[1].split(' / '))-{''}; use=rt & tops
                if len(use)!=1: ambiguous=True; continue
                code=next(iter(use)); bs={b for b,c in batch_pairs(t) if c==code}
                if not bs: ambiguous=True; continue
                pairs.add((code,' + '.join(sorted(bs))))
            valid=bool(len(pairs)==1 and not ambiguous)
            code,batch=next(iter(pairs)) if valid else (norm(e['面漆代碼']), '')
            if valid: bstatus='來源列明示混批' if ' + ' in batch else '來源列明示批號'
            elif len(pairs)>1: bstatus='多批號／批號衝突，待核對'
            else: bstatus='批號未能逐次確認'
            res=q.iloc[0]['紀錄結果'] if len(q)==1 else UNKNOWN
            rb=q.iloc[0]['結果判定方式'] if len(q)==1 else '無逐次結果證據'
            if int(count)==1 and matched.shape[0]==1 and res==UNKNOWN:
                res=e['首次試塗結果']; rb='單次事件結果'
            if n==1 and e['首次試塗結果'] in ['OK','NG','特採','特採待確認'] and res!=e['首次試塗結果'] and not (res=='OK' and e['首次試塗結果'] in ('特採','特採待確認') and e.get('人工確認',False)!=True):
                res=e['首次試塗結果']; rb='事件首次結果（含人工確認）'
            # Do not assign final event status to an unobserved last attempt: selected earlier trial can differ.
            out.append({'事件編號':eid,DATE:e[DATE],'訂單號碼':e['訂單號碼'],'訂單類型':e['訂單類型'],'PASS類別':('第'+pass_info(matched.iloc[0][REMARK])[0]+'PASS' if len(matched)==1 and pass_info(matched.iloc[0][REMARK])[0] else 'PASS未明（跨PASS事件）' if str(e['PASS類別']).startswith('跨PASS') else e['PASS類別']),'改善階段':e.get('改善階段',''),'試塗序次':n,'原始試塗序次':q.iloc[0].get('原始試塗序次',n) if len(q)==1 else np.nan,'面漆代碼':code,'本次面漆批號':batch,'試塗結果':res,'結果依據':rb,'批號判定':bstatus,'原始列號':', '.join(map(str,matched['原始列號'].tolist())),'試塗證據':fragments or ('\n'.join(matched[REMARK].astype(str)) if not matched.empty else '次數已判定，缺逐次來源證據'),'納入批號統計':valid and ' + ' not in batch})
    return pd.DataFrame(out,columns=columns)


def event_main_view(d):
    return d[[c for c in EVENT_MAIN_COLUMNS+['人工確認狀態','人工確認','改善階段'] if c in d.columns]].copy()


def unknown_count_view(d):
    cols=[*EVENT_MAIN_COLUMNS,'人工確認狀態','人工確認','已知至少次數','次數判定依據','原始列號',REMARK]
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
    for col in ('底漆代碼','面漆代碼'):
        if col in d:
            d[col]=d[col].map(lambda value:' / '.join(c.strip() for c in norm(value).split(' / ') if valid_material_code(c)))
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


def excel_bytes(tables):
    buf=io.BytesIO()
    with pd.ExcelWriter(buf,engine='openpyxl') as w:
        for name,d in tables.items():
            if not isinstance(d,pd.DataFrame): continue
            d=d.copy(); d=d.replace([np.inf,-np.inf],np.nan)
            compact=any('\n' in str(c) for c in d.columns)
            if compact:
                for c in d.columns[2:]: d[c]=d[c].astype(object).where(d[c].notna(),'—')
            # Avoid formula injection from source remarks.
            for c in d.select_dtypes(include=['object','string']).columns: d[c]=d[c].map(lambda v: "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v)
            d.to_excel(w,sheet_name=name[:31],index=False); ws=w.sheets[name[:31]]; ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
            from openpyxl.styles import Font,PatternFill,Alignment
            for cell in ws[1]:
                cell.font=Font(bold=True,color='FFFFFF'); cell.fill=PatternFill('solid',fgColor='244A68')
                if compact: cell.alignment=Alignment(wrap_text=True,vertical='center',horizontal='center')
            if compact: ws.row_dimensions[1].height=54
            for col in ws.columns:
                letter=col[0].column_letter; ws.column_dimensions[letter].width=(18 if col[0].column==1 else 32 if col[0].column==2 else 27) if compact else min(48,max(12,len(str(col[0].value))*2+2))
                for cell in col[1:]:
                    if col[0].value==DATE and isinstance(cell.value,(dt.datetime,dt.date)): cell.number_format='yyyy-mm-dd'
                    elif isinstance(cell.value,float): cell.number_format='0.##'
    return buf.getvalue()


def fmt(x):
    if pd.isna(x): return '—'
    if isinstance(x,(int,float,np.number)): return f'{x:,.2f}'.rstrip('0').rstrip('.') if float(x)%1 else f'{x:,.0f}'
    return str(x)


LAYERS=['面漆','底漆','背底漆','背面漆','正面（層別未明）','背面（層別未明）','製程因素','塗層未確認']


LAYER_RE=re.compile(r'背(?:面)?底漆|背底(?![漆膜])|背底(?=膜厚)|背面漆|背漆|正面底漆|正面底|正底漆|面底漆|面底|正底|底漆|正面漆|面漆|正面|背面')


SURFACE_DEFECTS={
 '髮絲紋':r'髮絲(?:紋路|紋)?','顆粒感':r'顆粒(?:感)?','氣泡':r'氣泡|起泡',
 '火山孔':r'火山孔','針孔':r'針孔','游痕':r'游痕|遊痕','水痕':r'水痕',
 '龜裂':r'龜裂|裂紋','輥痕':r'輥痕|滾輪痕','壓痕':r'壓痕','刮傷':r'刮傷|劃傷',
 '浮色':r'浮色','污染':r'污染','塗膜不均':r'(?:塗抹|塗膜|塗裝)[^,，。;；/\n]{0,5}?不均',
 '縮孔':r'縮孔','橘皮':r'橘皮|橙皮','流掛':r'流掛','露底':r'露底',
}


SURFACE_UNKNOWN='表面樣態不佳'


FAULTS={
 '膜厚不足':r'(?:總膜厚|膜厚)(?:(?!膜厚|底漆|面漆|光澤|色差)[^,，。;；/\n、]){0,12}?(?:不足|過低|偏低|低於下限)',
 '膜厚過高':r'(?:總膜厚|膜厚)(?:(?!膜厚|底漆|面漆|光澤|色差)[^,，。;；/\n、]){0,12}?(?:過高|偏高|超過|超標|高於上限)|覆塗\s*\d+(?:\.\d+)?\s*um\s*過高',
 '膜厚異常（方向未註明）':r'膜厚(?:不符|異常|NG)',
 '色差異常':r'色差[^,，。;；/\n、]{0,20}?(?:過大|不符|超規|超過|異常|明顯|NG|有落差)|色差\s*(?:Δ?E\*?\s*)?[>＞]\s*\d+(?:\.\d+)?|偏色',
 '光澤不足':r'光澤[^,，。;；/\n、]{0,15}?(?:不足|過低|偏低|低於下限)',
 '光澤過高':r'光澤[^,，。;；/\n、]{0,18}?(?:過高|偏高|超過|超標)',
 '光澤異常（方向未註明）':r'光澤(?:不符|異常|NG)|(?:試塗結果\s*[:：]?\s*NG\s*[/／]\s*)?正面光澤(?=經詢[^,，。;；/\n、]{0,45}同意光澤上限)',
 '流動性不佳':r'流動性(?:不佳|差|異常)', '漆盤溢出':r'漆盤[^,，。;；/\n、]{0,15}溢出',
 '黏度過高':r'(?:黏度|粘度)[^,，。;；/\n、]{0,10}?(?:過高|偏高)',
 '黏度過低':r'(?:黏度|粘度)[^,，。;；/\n、]{0,10}?(?:過低|偏低|不足)',
 '黏度異常（方向未註明）':r'(?:黏度|粘度)\s*(?:異常|NG|不符)',
 **SURFACE_DEFECTS,
 SURFACE_UNKNOWN:r'(?:表面(?:品質|樣態|外觀)?|樣態|輥面)(?:與前次生產)?(?:也)?\s*(?:不佳|不良|NG|異常|不符)|輥面樣態不佳',
 'MEK耐溶劑異常':r'MEK(?:(?!OK|合格|通過|NG|見底漆|脫漆|不合格|未達)[^,，。;；/\n、]){0,26}?(?:NG|見底漆|脫漆|試驗差|不合格|未達)',
 '鉛筆硬度異常':r'鉛筆硬度[^,，。;；/\n、]{0,20}?NG',
 '物性異常（項目未註明）':r'物性(?:不符|異常|NG)',
 '塗料不相容':r'不相容','塗料異常（項目未註明）':r'油漆異常|塗料異常',
 '輥輪異常':r'輥輪[^,，。;；/\n、]{0,8}?(?:異常|損傷)',
 '電腦色差板異常':r'電腦色差板異常','設備異常（項目未註明）':r'設備異常',
 '冷卻水壓不足':r'水壓不足','導板掉落':r'導板掉落','邊波':r'邊波(?:產出)?NG',
}


PROCESS_FAULTS={'輥輪異常','電腦色差板異常','設備異常（項目未註明）','冷卻水壓不足','導板掉落','邊波','漆盤溢出'}


FAULT_RE={k:re.compile(v,re.I) for k,v in FAULTS.items()}


FAULT_COLUMNS=['事件編號','試塗序次','試塗階段','試塗結果','案件最終判定','生產判定','異常塗層','層別判定','塗料代碼','塗料批號','異常內容','異常角色','關聯異常','同段處置紀錄','調整對象','匹配詞','原始列號','判定依據']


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
        t=r[REMARK]
        for _,_,code,layer in material_mentions(t):
            if layer in codes:
                codes[layer].add(code)
                pairs[layer].update(b for b,c in batch_pairs(t) if c==code)
    for layer,col in [('面漆','面漆代碼'),('底漆','底漆代碼')]:
        codes[layer].update(c for c in norm(event.get(col,'')).split(' / ') if c)
    return {l:(' / '.join(sorted(codes[l])),' / '.join(sorted(pairs[l]))) for l in LAYERS}


def explicit_material_scope(text):
    """A paint declaration is evidence of the tested layer, not proof of material root cause."""
    layers=set(); unresolved=False
    for _,_,_,lay in material_mentions(text):
        if lay in ('面漆','底漆','背底漆','背面漆'): layers.add(lay)
        else: unresolved=True
    return layers,unresolved


def single_trial_layer(text, materials, src):
    layers,unresolved=explicit_material_scope(text)
    if unresolved:
        codes={m.group().upper() for m in PAINT.finditer(text)}
        if not layers and len(codes)==1 and next(iter(codes)).startswith('PNBCE') and materials['面漆'][0]==next(iter(codes)) and not any(materials[l][0] for l in ('底漆','背底漆','背面漆')) and not re.search(r'背(?:面)?(?:漆|底漆)?\s*[:：]?\s*(?:PN|PS|TSB)',text,re.I): return '面漆'
        return None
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



# Nominal specification is not a lower control/specification limit.
# In absence of an explicit tolerance, only a substantial nominal shortfall
# supports a tentative layer classification, and only when the operator records
# a thickness-shortage fault in the SAME trial. Never create an NG from numbers.
PRIMER_INFERENCE_SHORTFALL=0.20
THICKNESS_NUMBER=r'\d+(?:\.\d+)?'
THICKNESS_UNIT=r'(?:um|μm|µm)'
FRONT_PAIR_RE=re.compile(
    r'(?<!背)(?:正面漆|面漆)\s*[:：]?[^\n;；。()]{0,85}?\(\s*'
    r'('+THICKNESS_NUMBER+r')\s*(?:'+THICKNESS_UNIT+r')?\s*\+\s*'
    r'('+THICKNESS_NUMBER+r')\s*(?:'+THICKNESS_UNIT+r')?\s*\)', re.I)
PRIMER_VALUE_RE=re.compile(
    r'(?<![背面])(?:正面底漆|正底漆|面底漆|底漆|面底|正底)\s*(?:膜厚)?\s*[:：=]?\s*'
    r'('+THICKNESS_NUMBER+r')\s*'+THICKNESS_UNIT+r'(?![A-Za-z0-9])',re.I)

def front_nominal_pairs(text):
    # Restrict the pair to the job header, not adjustments or later trial measurements.
    t=norm(text); chunks=fault_segments(t)
    hdr=chunks[0][1] if chunks and chunks[0][0] is None else ''
    vals={(float(m.group(1)),float(m.group(2))) for m in FRONT_PAIR_RE.finditer(hdr)}
    # PNBCE is the front topcoat family; e.g. 46PNBCE18KD(20+7um).
    # A bare two-layer pair is usable only when the material parser confirms the topcoat.
    for _,end,code,lay in material_mentions(hdr):
        if lay!='面漆' or not code.startswith('PNBCE'): continue
        m=re.match(r'\s*\(\s*('+THICKNESS_NUMBER+r')\s*(?:'+THICKNESS_UNIT+r')?\s*\+\s*('+THICKNESS_NUMBER+r')\s*(?:'+THICKNESS_UNIT+r')?\s*\)',hdr[end:],re.I)
        if m: vals.add((float(m.group(1)),float(m.group(2))))
    return {pair for pair in vals if pair[0]>0 and pair[1]>0}

def front_primer_values(segment):
    t=norm(segment)
    return {float(m.group(1)) for m in PRIMER_VALUE_RE.finditer(t) if not re.search(r'(?:背面|背)\s*$',t[max(0,m.start()-6):m.start()])}

MEK_TEST_RE=re.compile(r'MEK\s*(?:(\d+(?:\.\d+)?)\s*(?:下|次|回)?\s*)?(?:(?!OK|NG|見底漆|脫漆|合格|通過|未達|不合格)[^,，。;；/\n、]){0,12}?(不合格|未達|見底漆|脫漆|試驗差|NG|OK|合格|通過)(?![A-Z])',re.I)
MEK_REAR_RE=re.compile(r'背(?:面)?(?:底漆|漆|底)?\s*(?:膜厚|光澤|色差|MEK|[:：]\s*(?:PN|PS|TSB))',re.I)
THICKNESS_INFERENCE_ROLE='異常原因合理推定（非規格判定）'

def mek_item_records(segment,front=False,rear=False):
    """Read the MEK item only, never an overall trial result; retain original match."""
    t=norm(segment); out=[]
    for m in MEK_TEST_RE.finditer(t):
        prefix=re.split(r'[,，。;；/\n、]',t[:m.start()])[-1]
        if re.search(r'若|假如|預計|目標|標準|要求|規格|需達|至少|不得|確認是否|待測|再測|未測',prefix): continue
        if re.search(r'未見底漆|不見底漆|沒有見底漆|無見底漆|未脫漆|無脫漆',m.group()): continue
        direct=DIRECT_FAULT_LABEL.search(prefix)
        if direct:
            lay=layer_name(direct.group().strip().rstrip('的之'))
        elif '見底漆' in m.group() and front and not rear:
            # The visible primer is underneath the tested topcoat, not the failing layer.
            lay='面漆'
        elif front and not rear: lay='面漆'
        else: lay='塗層未確認'
        result='OK' if m.group(2).upper() in ('OK','合格','通過') else 'NG'
        out.append((lay,result,m.group(),m.start(),m.end()))
    return out

def front_paired_measurements(segment,explicit_front_only=False):
    """Subtract paired primer from total on the SAME measurement line, never across N/S or trials."""
    # Adjacent fields such as 膜厚20.2um底漆2.0um are also valid when units are explicit.
    pattern=r'(?<![背底漆面正總])(?:正面(?:漆)?總膜厚|正面膜厚|總膜厚|膜厚)\s*[:：=]?\s*('+THICKNESS_NUMBER+r')\s*(?:(?:'+THICKNESS_UNIT+r')\s*[/／,，、 ]*|[/／,，、 ]+)\s*(?:正面底漆|正底漆|面底漆|底漆|面底|正底)\s*(?:膜厚)?\s*[:：=]?\s*('+THICKNESS_NUMBER+r')\s*'+THICKNESS_UNIT+r'(?![A-Za-z0-9])'
    out=[]
    for line in norm(segment).splitlines():
        if MEK_REAR_RE.search(line) or re.search(r'背面|背底|背漆',line): continue
        for m in re.finditer(pattern,line,re.I):
            if explicit_front_only and not m.group().startswith('正面'): continue
            total,prime=map(float,m.groups())
            if total>=prime>0: out.append((total-prime,prime))
    return out

def paired_front_thickness_targets(category,segment,clause,match,scope_nominals,front,rear):
    """Use declared abnormal direction and paired measurements, never create NG from readings alone.
    Return None if inapplicable; [] for a known paired reading without a defensible layer assignment.
    The existing 20% nominal-deviation rule is a recognition threshold, not a tolerance.
    """
    if category not in ('膜厚不足','膜厚過高') or not front:
        return None,''
    prefix=clause[:match.start()]
    # A named layer wins; a front-total label is not a layer name.
    if DIRECT_FAULT_LABEL.search(prefix) and not ('總膜厚' in match.group() and re.search(r'正面漆\s*$',prefix)):
        return None,''
    explicit_front=bool(re.search(r'正面(?:漆)?\s*$',prefix))
    if re.search(r'正背面|正[、及與和]背面|正面[及與和]背面|背面|背底|背漆',prefix):
        return None,''
    if rear and not explicit_front: return None,''
    values=front_paired_measurements(segment,explicit_front_only=rear)
    if len(scope_nominals)!=1 or not values:
        return None,''
    top,primer=next(iter(scope_nominals))
    sign=-1 if category=='膜厚不足' else 1
    targets=[]
    # Multiple paired readings must support the same direction; no copying of another attempt.
    for lay,nom,index in [('面漆',top,0),('底漆',primer,1)]:
        if all(sign*(pair[index]-nom)/nom+1e-12>=PRIMER_INFERENCE_SHORTFALL for pair in values):
            targets.append((lay,True))
    readings='；'.join(f'總膜厚{a+b:.2f}um−底漆{b:.2f}um=面漆{a:.2f}um；面漆偏離{(a-top)/top*100:+.2f}%、底漆偏離{(b-primer)/primer*100:+.2f}%' for a,b in values)
    reason=f'同次明示{category}；名目面漆{top:g}+底漆{primer:g}um；{readings}；'
    if not targets:
        # For a documented total-film fault, identify the dominant contributor
        # from absolute micrometre deviations, not an arbitrary spec tolerance.
        for lay,nom,index in [('面漆',top,0),('底漆',primer,1)]:
            def dominant(pair):
                d=[max(0,sign*(pair[0]-top)),max(0,sign*(pair[1]-primer))]
                return sign*(sum(pair)-top-primer)>1e-9 and sum(d)>0 and d[index]/sum(d)>=0.70
            if all(dominant(pair) for pair in values):
                targets.append((lay,True))
        reason+=('依同次各配對量測膜厚偏差貢獻占70%以上合理推定主要處理層：'+'、'.join(l for l,_ in targets)) if targets else '無一致主要偏差層，層別待確認'
    else:
        reason+='依同次各配對量測及名目偏差至少20%合理推定'+'、'.join(l for l,_ in targets)
    return targets,reason+'；非品質規格或確認根因'

def mek_thickness_inference(segment,scope_nominals,front,rear):
    """Only a linked explicit overall NG + MEK evidence + correction + paired measurements.
    Nominal deviation is supporting evidence, not a specification violation."""
    if not front or rear or len(scope_nominals)!=1: return []
    t=norm(segment); measurements=front_paired_measurements(t)
    if not measurements: return []
    top,primer=next(iter(scope_nominals))
    tests=mek_item_records(t,front,rear)
    top_tests=[x for x in tests if x[0]=='面漆']
    result={x[1] for x in top_tests}
    evidence='；'.join(f'面漆{a:g}um／底漆{b:g}um' for a,b in measurements)
    if result=={'NG'} and any('見底漆' in x[2] for x in top_tests) and re.search(r'(?:調整|調高|增加|提高|加厚)(?:面漆)?膜厚',t) and all(a<=top*(1-PRIMER_INFERENCE_SHORTFALL)+1e-9 for a,b in measurements):
        return [('面漆','膜厚不足','MEK耐溶劑異常',f'同次MEK見底漆及調整膜厚；名目{top:g}+{primer:g}um；{evidence}；面漆均低於名目至少20%，合理推定，非規格下限/唯一根因')]
    if result=={'OK'} and re.search(r'(?<!背)(?:正面底漆|正底漆|面底漆|底漆)\s*(?:添加|加入|補加|加)\s*(?:稀釋劑|溶劑)',t) and all(b>=primer*(1+PRIMER_INFERENCE_SHORTFALL)-1e-9 for a,b in measurements):
        return [('底漆','膜厚過高','',f'同次面漆MEK OK、底漆加溶劑再試；名目{top:g}+{primer:g}um；{evidence}；底漆均高於名目至少20%，合理推定，非確認超規或唯一根因')]
    return []

def nominal_primer_shortage(segment, clause, match, scope_nominals):
    """Return (layer override or None, evidence). Direct fault layer wins.
    A paired nominal 20+10 means nominal top/primer only for a front coat header.
    Treat generic thickness shortage as a potential primer issue, not proof of
    root cause; if the evidence is inadequate, leave the layer unresolved.
    """
    prefix=clause[:match.start()]
    explicit=re.search(r'(?:背面底漆|背底漆|正面底漆|正底漆|面底漆|背面漆|背漆|正面漆|面漆|底漆)\s*(?:的|之)?\s*$',prefix)
    if explicit or '總膜厚' in match.group() or re.search(r'正面(?:漆)?總膜厚',clause):
        return None,''
    # Only one unambiguous actual value in this trial; don't use future values.
    measured=front_primer_values(segment)
    if not measured and not scope_nominals:
        return None,''
    if len(scope_nominals)!=1 or len(measured)!=1:
        return '塗層未確認','膜厚不足未明示層別；缺單一正面雙層規格或本次底漆實測，待核對'
    top,primer=next(iter(scope_nominals)); value=next(iter(measured))
    delta=(primer-value)/primer
    if delta+1e-12>=PRIMER_INFERENCE_SHORTFALL:
        return '底漆',f'合理推定：正面名目規格{top:g}+{primer:g}um，本次底漆{value:g}um（低於名目{delta*100:.2f}%），且同次紀錄膜厚不足；非確認規格下限或唯一根因'
    return '塗層未確認',f'正面名目規格{top:g}+{primer:g}um，本次底漆{value:g}um；未達暫定明顯短少判定條件或無明示層別，待核對'



# An adjustment is a separate observation, not evidence of a defect located on that layer.
ACTION_VERB=r'(?:添加|加入|補加|追加|加(?=\s*(?:\d|稀釋|溶劑|油漆|塗料|水))|減少|調整|調高|調低|調降|提高|降低|更換|換料|換漆|清洗|檢修|關閉|移除|加設)'
ACTION_STOP=r'[^,，。;；/\n&、()]{0,40}'
ACTION_RE=re.compile(ACTION_VERB+ACTION_STOP,re.I)
COAT_LABELS=r'背面底漆|背底漆|背底|背面漆|背漆|正面底漆|正底漆|面底漆|面底|正底|正面漆|面漆|底漆'
ADJUST_LABEL_RE=re.compile(r'(?:'+COAT_LABELS+r')\s*(?:之|的)?\s*'+ACTION_VERB,re.I)
ADJUST_GAP=re.compile(ACTION_VERB+r'|稀釋劑|溶劑|調漆|\d+(?:\.\d+)?\s*(?:um|GU|KG|L)(?![A-Za-z0-9])',re.I)
DIRECT_FAULT_LABEL=re.compile(r'(?:'+COAT_LABELS+r')\s*(?:的|之)?\s*$',re.I)

def action_records(segment,materials):
    """Find explicit adjustment target and raw action. No effect attribution."""
    t=norm(segment); rows=[]
    for m in ACTION_RE.finditer(t):
        act=m.group().strip(); prefix=t[max(0,m.start()-35):m.start()]
        if '爐溫' in act:
            profile=re.match(r'(?:調整|調高|調低|調降|提高|降低)\s*(?:\d+樓)?\s*爐溫\s*\d+(?:\.\d+)?(?:\s*,\s*\d+(?:\.\d+)?)+(?:\s*(?:>|→|->)\s*\d+(?:\.\d+)?(?:\s*,\s*\d+(?:\.\d+)?)+)?',t[m.start():],re.I)
            if profile: act=profile.group()
        near=re.search(r'('+COAT_LABELS+r')\s*(?:之|的)?\s*$',prefix)
        layer='調整對象未確認'
        if near: layer=layer_name(near.group(1))
        else:
            # The object may follow the verb (調整面底漆黏度).
            after=re.match(ACTION_VERB+r'\s*('+COAT_LABELS+r')',act,re.I)
            if after: layer=layer_name(after.group(1))
            elif re.search(r'爐溫|線速|輥輪|導板|水壓|設備|漆盤|間隙',act): layer='製程因素'
            else:
                hits=set()
                for lay,(codes,_) in materials.items():
                    for code in codes.split(' / '):
                        if code and re.search(r'(?:'+re.escape(code)+r'|(?<![A-Z0-9])'+re.escape(code[-4:])+r')\s*$',prefix,re.I): hits.add(lay)
                if len(hits)==1: layer=next(iter(hits))
        if near: act=near.group(1)+act
        rows.append((layer,act))
    return list(dict.fromkeys(rows))

def surface_coat_rule(category,clause,match,segment,materials,scope_layer,targets):
    """Exposed surface/appearance classification, never underlying root-cause assignment."""
    if category not in SURFACE_DEFECTS and category!=SURFACE_UNKNOWN and not category.startswith(('色差','光澤')): return targets,''
    if len(targets)!=1: return targets,''
    prefix=clause[:match.start()]
    if DIRECT_FAULT_LABEL.search(prefix): return targets,''
    if targets[0][0] in ('背底漆','背面漆','製程因素','背面（層別未明）') and not targets[0][1]: return targets,''
    # Explicit rear-side evidence blocks generic front inference. A rear primer
    # adjustment alone does not imply the defect is on the rear side.
    front=bool(materials['面漆'][0] or scope_layer=='面漆')
    rear=bool(materials['背底漆'][0] or materials['背面漆'][0] or re.search(r'背(?:面)?(?:底漆|漆|底)?\s*(?:膜厚|光澤|色差|[:：]?\s*\d+(?:\.\d+)?\s*(?:um|GU))',segment,re.I))
    explicit_front=bool(re.search(r'正面\s*(?:的|之)?\s*$',prefix))
    # A primer-only job can have a primer surface defect; front/top declaration
    # plus a generic exposed appearance issue supports tentative top attribution.
    if front and (not rear or explicit_front) and (not re.search(r'背面\s*$',prefix)):
        if targets[0][0] in ('塗層未確認','正面（層別未明）') or targets[0][1]:
            return [('面漆',True)],'合理推定：面漆試塗／正面外觀量測之表現異常；處置對象另列，不代表面漆為根因'
    return targets,''

def extract_trial_adjustments(events,links):
    rows=[]
    for _,ev in events.iterrows():
        eid=ev['事件編號']; src=links[links['事件編號'].eq(eid)]; materials=layer_materials(ev,src)
        for _,r in src.iterrows():
            if not bool(r.get('計入試塗停機',True)): continue
            om=json.loads(r.get('原始次序對照') or '{}') if isinstance(r.get('原始次序對照'),str) else {}
            for n,seg in fault_segments(current_trial_text(r[REMARK])):
                if n is not None: n=om.get(str(n),n)
                elif pd.notna(r.get('推定試塗序次')): n=int(r['推定試塗序次'])
                elif ev.get('試塗次數')==1 and not re.search(r'最終試塗結果',seg): n=1
                for lay,act in action_records(seg,materials):
                    rows.append({'事件編號':eid,'試塗序次':n if n is not None else np.nan,'調整對象':lay,'調整內容':act,'原始列號':str(r['原始列號'])})
    return pd.DataFrame(rows,columns=['事件編號','試塗序次','調整對象','調整內容','原始列號']).drop_duplicates()


PRIMER_SURFACE_CHAIN_RULE='連續試塗業務規則（使用者確認）'
PRIMER_SOLVENT_RE=re.compile(r'(?<!背)(?:正面底漆|正底漆|面底漆|底漆)\s*(?:添加|加入|補加|追加|加)\s*(?:稀釋劑|溶劑)',re.I)
SURFACE_CATEGORIES=set(SURFACE_DEFECTS)|{SURFACE_UNKNOWN}

def linked_ng_contexts(event,src,detail,materials,allowed_results=('NG',)):
    """Actual attempts with ordinal-specific evidence and verified top batch or identical batch combination.
    Shared context for all cross-attempt rules; no cross-order or cross-PASS copying.
    """
    if detail is None or detail.empty or not norm(event.get('訂單號碼','')): return {}
    # Do not use mixed/unknown coat scopes or uncertain order/pass links.
    if any(materials[l][0] for l in ('背面漆','背底漆')): return {}
    top=norm(event.get('面漆代碼',''))
    if not top or ' / ' in top: return {}
    flags=norm(event.get('確認事項',''))
    if re.search(r'衝突|矛盾|跨PASS|承接來源待確認',flags) or norm(event.get('PASS類別','')).startswith('跨PASS'): return {}
    obs=detail[detail['事件編號'].eq(event['事件編號'])]
    contexts={}
    for n,h in obs.groupby('試塗序次'):
        if pd.isna(n) or len(h)!=1: continue
        r=h.iloc[0]
        if r['紀錄結果'] not in allowed_results: continue
        evidence=norm(r.get('原始片段',''))
        refs={int(x) for x in re.findall(r'Excel列(\d+)[:：]',evidence)}
        if not refs: continue
        source=src[src['原始列號'].isin(refs)]
        if len(source)!=len(refs): continue
        batches=set(); passes=set(); valid=True
        for _,sr in source.iterrows():
            text=norm(sr[REMARK])
            bs={b for b,c in batch_pairs(text) if c==top}
            if not bs:
                valid=False; break
            batches.add(' + '.join(sorted(bs)))
            pn=pass_info(text)[0]
            if pn: passes.add(pn)
        if not valid or len(batches)!=1 or len(passes)>1 or MEK_REAR_RE.search(evidence): continue
        fragments=[x for x in re.split(r'Excel列\d+[:：]',evidence)[1:] if x.strip()]
        if not fragments: continue
        text='\n'.join(fragments)
        tests=mek_item_records(text,True,False)
        raw_n=pd.to_numeric(r.get('原始試塗序次',n),errors='coerce')
        if pd.isna(raw_n): continue
        contexts[int(n)]={'text':text,'refs':refs,'batch':next(iter(batches)),'pass':next(iter(passes),''),'raw_n':int(raw_n),'result':r['紀錄結果'],'tests':'；'.join(x[2] for x in tests if x[0]=='面漆'),'mek_tests':tests}

    return contexts

def consecutive_same_batch(contexts):
    for n,prev in sorted(contexts.items()):
        nxt=contexts.get(n+1)
        if not nxt or prev['raw_n']+1!=nxt['raw_n'] or prev['batch']!=nxt['batch']: continue
        if prev['pass'] and nxt['pass'] and prev['pass']!=nxt['pass']: continue
        yield n,prev,nxt

def apply_primer_surface_chain(items,event,src,detail,materials,contexts):
    """User-approved operational classification of primer surface continuity."""
    top=norm(event.get('面漆代碼',''))
    for n,prev,nxt in consecutive_same_batch(contexts):
        if any({x[1] for x in c['mek_tests'] if x[0]=='面漆'}!={'OK'} or any(x[1]=='NG' for x in c['mek_tests']) for c in (prev,nxt)): continue
        # Require an actual solvent action and retry, rather than a hypothetical suggestion.
        sol=PRIMER_SOLVENT_RE.search(prev['text'])
        if not sol or not FOLLOWUP.search(prev['text'][sol.start():]): continue
        if re.search(r'若|假如|預計|預定|建議|待確認後',prev['text'][max(0,sol.start()-12):sol.start()]): continue
        actions=action_records(prev['text'],materials)
        if any(lay in ('面漆','背面漆','背底漆') for lay,_ in actions): continue
        prev_items=[x for x in items if x['試塗序次']==n]
        next_items=[x for x in items if x['試塗序次']==n+1]
        # Do not override a specifically identified different layer, specific surface
        # defect, or evidence of another independent problem in the previous attempt.
        def generic_surface(x):
            return (x['異常內容']==SURFACE_UNKNOWN and x['異常塗層'] in ('面漆','正面（層別未明）','塗層未確認')
                    and x['層別判定'] in ('合理推定','未確認'))
        prev_generic=[x for x in prev_items if generic_surface(x)]
        if any(x['異常塗層']!='底漆' and x not in prev_generic for x in prev_items): continue
        if any(x['異常內容'] in SURFACE_DEFECTS for x in prev_items+next_items): continue
        candidates=[x for x in next_items if x['異常內容']==SURFACE_UNKNOWN
                    and x['異常塗層'] in ('面漆','正面（層別未明）','塗層未確認')
                    and x['層別判定'] in ('合理推定','未確認')]
        if not candidates: continue
        if any(x['異常內容']==SURFACE_UNKNOWN and x not in candidates for x in next_items): continue
        # An explicit named next-trial coating or code always beats sequence logic.
        if any(x['異常內容']==SURFACE_UNKNOWN and x['層別判定']=='明示／製程' for x in next_items): continue
        evidence=(f'{PRIMER_SURFACE_CHAIN_RULE}；同訂單{event["訂單號碼"]}／同面漆{top}／同批號{prev["batch"]}；'
                  f'第{prev["raw_n"]}次NG（原始列{",".join(map(str,sorted(prev["refs"]))) }）：{prev["tests"]}，底漆加溶劑後再試；'
                  f'第{nxt["raw_n"]}次NG（原始列{",".join(map(str,sorted(nxt["refs"]))) }）：{nxt["tests"]}，{SURFACE_UNKNOWN}；'
                  '依使用者確認之跨次分析規則，兩次均歸入底漆表面樣態不佳；非獨立根因實驗。')
        pc,pb=materials.get('底漆',('',''))
        # Reassign only the generic next-trial surface item; leave other recorded faults intact.
        for old in candidates:
            old.update({'異常塗層':'底漆','層別判定':PRIMER_SURFACE_CHAIN_RULE,'塗料代碼':pc,'塗料批號':pb,
                        '異常角色':'連續試塗分類（本次明示表面異常）',
                        '判定依據':old['匹配詞']+' ｜ '+evidence})
        for old in prev_generic:
            old.update({'異常塗層':'底漆','層別判定':PRIMER_SURFACE_CHAIN_RULE,'塗料代碼':pc,'塗料批號':pb,
                        '異常角色':'連續試塗分類（本次明示表面異常）','判定依據':old['匹配詞']+' ｜ '+evidence})
        if not any(x['異常塗層']=='底漆' and x['異常內容']==SURFACE_UNKNOWN for x in prev_items):
            copy=candidates[0].copy()
            copy.update({'試塗序次':n,'試塗階段':'第'+str(n)+'次','試塗結果':'NG','異常角色':'連續試塗分類（本次未明示表面異常）',
                         '原始列號':', '.join(map(str,sorted(prev['refs']))),'匹配詞':'底漆加溶劑再試／後續表面樣態不佳',
                         '同段處置紀錄':' / '.join(a for _,a in actions),'調整對象':'底漆',
                         '判定依據':evidence+' ｜ 前次未直接記錄表面樣態用詞，依跨次業務規則回溯歸類。'})
            items.append(copy)
    return items

CONTINUITY_RULE='連續試塗異常延續規則（使用者確認）'
CONTINUATION_FAILURE=re.compile(r'同前(?:次|一試次)(?:異常|問題|缺陷|NG)|(?:相同|同樣)(?:異常|問題|缺陷)|(?:異常|問題|缺陷)(?:仍未|未|尚未)改善|(?:異常|問題|缺陷)(?:依舊|仍在|仍存在)|仍未改善|改善後仍NG',re.I)
RELEASE_CONFIRM=re.compile(r'(?:確認|同意|指示|允許)[^\n。；]{0,100}(?:生產|投產)',re.I)
REFERENCE_COMPARISON=re.compile(r'保留板|標準板|樣板|目視(?:比對|確認|須|需|同)|比對|依前次|同前次',re.I)

def defect_subject(category):
    if category.startswith('色差'): return r'色差|目視色|顏色'
    if category.startswith('膜厚'): return r'膜厚'
    if category.startswith('光澤'): return r'光澤'
    if category in SURFACE_CATEGORIES: return r'表面(?:品質|樣態|外觀)?|樣態|'+re.escape(category)
    if category.startswith('MEK'): return r'MEK'
    if category.startswith('黏度'): return r'黏度|粘度'
    return re.escape(category)

def apply_defect_continuity(items,event,materials,contexts):
    """A later NG without a named new defect can inherit one uniquely documented
    earlier defect only with same-order/batch continuity and affirmative textual
    evidence of the same problem or specific approved quality condition.
    Never copy an OK result, a prior batch, or an ambiguous multi-fault trial.
    """
    for n,prev,nxt in consecutive_same_batch(contexts):
        if not FOLLOWUP.search(prev['text']): continue
        prior=[x for x in items if x['試塗序次']==n]
        current=[x for x in items if x['試塗序次']==n+1]
        if current: continue   # actual newly named faults have priority
        # Unlocated new evidence is a reason not to invent a trial-level assignment.
        if any(pd.isna(x['試塗序次']) for x in items): continue
        unique={(x['異常塗層'],x['異常內容']) for x in prior}
        if len(unique)!=1: continue
        lay,category=next(iter(unique))
        if lay not in ('面漆','底漆','背底漆'): continue
        original=prior[0]; subject=defect_subject(category); text=nxt['text']
        if '連續試塗分類（本次未明示' in original.get('異常角色',''): continue
        # The current note must not record a conflicting item pass/improvement.
        if category.startswith('MEK') and any(x[1]=='OK' for x in nxt['mek_tests']): continue
        if re.search(r'(?:'+subject+r')[^,，。；;\n/]{0,12}(?:OK|正常|合格|已改善|已解決|已消失)|(?:無|未見|未發現)[^,，。；;\n/]{0,6}(?:'+subject+r')',text,re.I): continue
        continuation=CONTINUATION_FAILURE.search(text)
        approval=RELEASE_CONFIRM.search(text)
        reference=REFERENCE_COMPARISON.search(text)
        quality_subject=bool(re.search(subject,text,re.I))
        # Require the specific previous quality property in the new production
        # authorization, not just a generic "approved" or a numeric reading.
        accepted_condition=bool(approval and reference and re.search(subject,approval.group(),re.I) and quality_subject)
        if not (continuation or accepted_condition): continue
        current_action=action_records(text,materials)
        if any(target in ('面漆','底漆','背底漆','背面漆') and target!=lay for target,_ in current_action): continue
        evidence=(f'{CONTINUITY_RULE}；同訂單{event["訂單號碼"]}／同面漆{event["面漆代碼"]}／同批號{prev["batch"]}；'
                  f'第{prev["raw_n"]}次NG，原始列{",".join(map(str,sorted(prev["refs"])))}：{original["匹配詞"]}，再試；'
                  f'第{nxt["raw_n"]}次NG，原始列{",".join(map(str,sorted(nxt["refs"])))}：'
                  + (continuation.group() if continuation else reference.group()+'；'+approval.group())
                  + f'；無新異常項目或本項明示OK，依跨次業務規則延續{lay}：{category}；本次未直接記載此異常名稱，非獨立確認根因。')
        new=original.copy()
        raw_match=continuation.group() if continuation else reference.group()+'；'+approval.group()
        proc=' / '.join(a for _,a in current_action)
        if approval: proc=' / '.join(x for x in [proc,approval.group()] if x)
        new.update({'試塗序次':n+1,'試塗階段':'第'+str(n+1)+'次','試塗結果':'NG','層別判定':CONTINUITY_RULE,
                    '異常角色':'連續試塗分類（本次未明示異常名稱）','關聯異常':f'第{prev["raw_n"]}次：{category}',
                    '同段處置紀錄':proc,'調整對象':' / '.join(dict.fromkeys(l for l,_ in current_action)),
                    '匹配詞':raw_match,'原始列號':', '.join(map(str,sorted(nxt['refs']))),'判定依據':evidence})
        items.append(new)
    return items

OK_ADJUST_RULE='OK調整後投產業務規則（使用者確認）'
FILM_UP=r'添加|增加|加厚|加大|提高|提升|調高|調大|增厚|加'
FILM_DOWN=r'減少|降低|調低|調降|減薄|調小|減'
FRONT_COAT=r'正面底漆|正底漆|面底漆|面底|正底|底漆|正面漆|面漆'
DIRECT_RELEASE_RE=re.compile(r'直接\s*(?:正常|正式)?(?:生產|投產)|(?:調整|修正|改善|微調|增加|降低)後\s*(?:即可|可|正常|直接|正式)?(?:生產|投產)|(?:即可|可直接)(?:生產|投產)',re.I)

def ok_release_thickness_items(segment,scope_nominals,front,rear):
    """A documented directional film correction + same-trial readings + direct
    production, even for an overall OK, constitutes an operational issue.
    Directional instructions are stronger evidence than the earlier generic
    20% heuristic. Keep the OK status and audit the instruction/measurements.
    """
    t=norm(segment)
    if not front or rear or len(scope_nominals)!=1: return []
    release=DIRECT_RELEASE_RE.search(t)
    if not release or re.search(r'再試|重試|暫緩投產|暫不投產|不投產|不生產|不直接生產|不直接投產|不宜直接生產|暫緩生產|暫不生產|退料',t): return []
    top,primer=next(iter(scope_nominals))
    paired=front_paired_measurements(t)
    # Explicit front-primer readings may suffice for a named primer correction.
    readings={'面漆':[a for a,b in paired],'底漆':[b for a,b in paired] or sorted(front_primer_values(t))}
    # Require the same sentence/line as production approval. Avoid generic
    # solvent/viscosity additions and hypothetical/future trials.
    out=[]
    for direction,verbs in [('up',FILM_UP),('down',FILM_DOWN)]:
        # e.g. 添加底漆膜厚, 增加面底漆膜厚, 底漆膜厚調高, 底漆加厚
        p1=r'(?P<verb>'+verbs+r')\s*(?P<coat>'+FRONT_COAT+r')\s*(?:之|的)?\s*膜厚'
        p2=r'(?P<coat>'+FRONT_COAT+r')\s*(?:之|的)?\s*膜厚\s*(?P<verb>'+verbs+r')'
        p3=r'(?P<coat>'+FRONT_COAT+r')\s*(?P<verb>加厚|增厚|減薄)'
        for pat in (p1,p2,p3):
            for m in re.finditer(pat,t,re.I):
                verb=m.group('verb')
                if pat==p3 and ((direction=='up' and verb=='減薄') or (direction=='down' and verb in ('加厚','增厚'))): continue
                # Do not accidentally match a substring of 背底漆 or an explicit historical/conditional action.
                if re.search(r'背(?:面)?\s*$',t[max(0,m.start()-5):m.start()]): continue
                prefix=t[max(0,m.start()-25):m.start()]
                if re.search(r'若|假如|預計|預定|建議|待確認|不需|無需|無須|不必|未指示|(?:不|未|勿)\s*$',prefix): continue
                if m.end()>release.start() or release.start()-m.end()>75: continue
                between=t[m.end():release.start()]
                if re.search(r'[\n。；]|再試|重試|另行|下次|後續訂單',between): continue
                lay=layer_name(m.group('coat'))
                if lay not in readings: continue
                nom=top if lay=='面漆' else primer
                vals=readings[lay]
                if not vals: continue
                # Explicit increase/decrease and actual values must point the same way.
                if direction=='up' and not all(v<nom-1e-9 for v in vals): continue
                if direction=='down' and not all(v>nom+1e-9 for v in vals): continue
                defect='膜厚不足' if direction=='up' else '膜厚過高'
                ev='；'.join(f'{v:.2f}um（與名目差{(v-nom)/nom*100:+.2f}%）' for v in vals)
                proof=f'{OK_ADJUST_RULE}；原文指示{m.group()}，{release.group()}；{lay}名目{nom:.2f}um、本次實測{ev}；整次OK不變，依明確調整方向與實測記錄歸類，非規格判定。'
                out.append((lay,defect,m.group(),proof))
    return list({(lay,defect):(lay,defect,raw,proof) for lay,defect,raw,proof in out}.values())

IMPROVEMENT_STATUS='改善中'
IMPROVEMENT_RULE='試塗改善過程業務規則（使用者確認）'
IMPROVEMENT_BASIS='本次實測無新異常或NG，依業務規則判OK；延續前次處理項目'

def apply_intermediate_improvement(items,event,src,detail,materials):
    """Keep a linked retry's prior issue as purpose, independent of its result."""
    chosen=pd.to_numeric(event.get('採用試塗次序'),errors='coerce')
    contexts=linked_ng_contexts(event,src,detail,materials,allowed_results=('NG',UNKNOWN,'OK'))
    if not contexts: return items
    # Reserve a confirmed final OK for the accepted-retry rule; otherwise
    # preserve the processing purpose even when no final release is recorded.
    terminal=None
    if event.get('最終試塗結果')=='OK' and event.get('生產判定')=='可投產':
        candidate=int(chosen) if pd.notna(chosen) else max(contexts)
        if (pd.notna(chosen) or candidate==event.get('試塗次數')) and contexts.get(candidate,{}).get('result')=='OK':
            terminal=contexts[candidate]
            chosen=candidate
    if terminal is None: chosen=float('inf')
    if any(pd.isna(x['試塗序次']) for x in items): return items
    for n,prev,nxt in consecutive_same_batch(contexts):
        current=n+1
        if current>=chosen or nxt['result'] not in (UNKNOWN,'OK'): continue
        if not measured(nxt['text']): continue
        prior=[x for x in items if x['試塗序次']==n]
        if prev['result']!='NG' and not (prev['result'] in (UNKNOWN,'OK') and any(x['層別判定'] in (IMPROVEMENT_RULE,THICKNESS_CHAIN_RULE) for x in prior)): continue
        if any(x['試塗序次']==current for x in items): continue
        unique={(x['異常塗層'],x['異常內容']) for x in prior}
        if not unique or len({c for _,c in unique})!=1: continue
        if len(unique)>1 and not ({l for l,_ in unique}<={'面漆','底漆'} and next(iter(unique))[1] in ('膜厚不足','膜厚過高')): continue
        if any(l not in ('面漆','底漆','背底漆') for l,_ in unique): continue
        if any(l.startswith('背') for l,_ in unique) and (SKIP_REAR_RE.search(prev['text']) or SKIP_REAR_RE.search(nxt['text']) or FRONT_ONLY_RE.search(nxt['text'])): continue
        category=next(iter(unique))[1]
        subject=defect_subject(category); text=nxt['text']
        if category.startswith('MEK') and any(x[1]=='OK' for x in nxt['mek_tests']): continue
        if re.search(r'(?:'+subject+r')[^,，。；;\n/]{0,12}(?:OK|正常|合格|已改善|已解決|已消失)|(?:無|未見|未發現)[^,，。；;\n/]{0,6}(?:'+subject+r')',text,re.I): continue
        if re.search(r'特採|暫緩|退料|結果衝突|待確認|未量測|未測試|(?<![A-Z])NG(?![A-Z])|不合格|不佳|不足|過高|過低|異常',text,re.I) or QUALITY_RECHECK.search(text) or (nxt['result']==UNKNOWN and trial_release_text(text)): continue
        actions=action_records(text,materials)
        if any(target in ('面漆','底漆','背底漆','背面漆') and target not in {l for l,_ in unique} for target,_ in actions): continue
        proof=(f'{IMPROVEMENT_RULE}；同訂單{event["訂單號碼"]}／同面漆{event["面漆代碼"]}／同批號{prev["batch"]}；'
               f'第{prev["raw_n"]}次{category}（原始列{",".join(map(str,sorted(prev["refs"])))}）；'
               f'第{nxt["raw_n"]}次有實測、有無明示結果：{nxt["result"]}（原始列{",".join(map(str,sorted(nxt["refs"])))}）；'+
               (f'第{terminal["raw_n"]}次OK（原始列{",".join(map(str,sorted(terminal["refs"])))}）；' if terminal else '未確認最終採用條件；')+
               '本次為OK，處置持續改善；延續前次處理項目，非本次明示NG，不認定為已證實同一缺陷。')
        for original in {(x["異常塗層"],x["異常內容"]):x for x in prior}.values():
            new=original.copy()
            new.update({'試塗序次':current,'試塗階段':'第'+str(current)+'次','試塗結果':'OK',
                        '層別判定':IMPROVEMENT_RULE,'異常角色':'改善過程延續項目（非明示NG）',
                        '關聯異常':f'第{prev["raw_n"]}次：{category}',
                        '同段處置紀錄':' / '.join(['持續改善']+[a for _,a in actions]),
                        '調整對象':' / '.join(dict.fromkeys(l for l,_ in actions)),
                        '匹配詞':'前次異常／本次實測（處理目的）',
                        '原始列號':', '.join(map(str,sorted(nxt['refs']))),'判定依據':proof})
            items.append(new)
    return items

FINAL_REASON_RULE='前次異常再試關聯規則（使用者確認）'

def apply_accepted_retry_reason(items,event,src,detail,materials):
    """The accepted retry consumed a production trial to address prior issues.
    Include its verified reason in workload/related-trial analysis, without
    recording a new NG or asserting that the accepted coating still fails.
    """
    if event.get('最終試塗結果')!='OK' or event.get('生產判定')!='可投產': return items
    contexts=linked_ng_contexts(event,src,detail,materials,allowed_results=('NG',UNKNOWN,'OK'))
    if not contexts: return items
    selected=pd.to_numeric(event.get('採用試塗次序'),errors='coerce')
    chosen=int(selected) if pd.notna(selected) else max(contexts)
    if pd.isna(selected) and chosen!=event.get('試塗次數'): return items
    terminal=contexts.get(chosen)
    previous=contexts.get(chosen-1)
    if not terminal or not previous or terminal['result']!='OK': return items
    if terminal['raw_n']!=previous['raw_n']+1 or terminal['batch']!=previous['batch']: return items
    if terminal['pass'] and previous['pass'] and terminal['pass']!=previous['pass']: return items
    if not measured(terminal['text']): return items
    if any(pd.isna(x['試塗序次']) for x in items): return items
    prior=[x for x in items if x['試塗序次']==chosen-1]
    current=[x for x in items if x['試塗序次']==chosen]
    if not prior or previous['result'] not in ('NG',UNKNOWN,'OK'): return items
    if previous['result'] in (UNKNOWN,'OK') and any(x['層別判定'] not in (IMPROVEMENT_RULE,THICKNESS_CHAIN_RULE) for x in prior): return items
    # Do not carry ambiguous, process, or rear-side attributions into a front-coat trial.
    if any(x['異常塗層'] not in ('面漆','底漆','背底漆') for x in prior): return items
    prior_keys={(x['異常塗層'],x['異常內容']) for x in prior}
    current_keys={(x['異常塗層'],x['異常內容']) for x in current}
    # New explicitly recorded issues are authoritative; no silent copying over a changed diagnosis.
    if current_keys-prior_keys: return items
    actions=action_records(terminal['text'],materials)
    for original in prior:
        lay,category=original['異常塗層'],original['異常內容']
        if (lay,category) in current_keys: continue
        if lay.startswith('背') and (SKIP_REAR_RE.search(previous['text']) or SKIP_REAR_RE.search(terminal['text']) or FRONT_ONLY_RE.search(terminal['text'])): continue
        proof=(f'{FINAL_REASON_RULE}；同訂單{event["訂單號碼"]}／同面漆{event["面漆代碼"]}／同批號{terminal["batch"]}；'
               f'第{previous["raw_n"]}次處理{lay}：{category}（原始列{",".join(map(str,sorted(previous["refs"])))}）；'
               f'第{terminal["raw_n"]}次實測OK（原始列{",".join(map(str,sorted(terminal["refs"])))}）；'
               '本次仍為前項異常而執行之試塗，計入異常相關試塗次數；結果維持OK，不代表本次仍不合格或新增異常。'
               f'前次判定依據：{original["判定依據"]}')
        new=original.copy()
        new.update({'試塗序次':chosen,'試塗階段':'第'+str(chosen)+'次','試塗結果':'OK',
                    '層別判定':FINAL_REASON_RULE,'異常角色':'前次異常處理後OK（試塗原因，非本次NG）',
                    '關聯異常':f'第{previous["raw_n"]}次：{category}',
                    '同段處置紀錄':' / '.join(a for _,a in actions) or '改善後採用',
                    '調整對象':' / '.join(dict.fromkeys(l for l,_ in actions)),
                    '匹配詞':'前次異常改善／本次OK採用',
                    '原始列號':', '.join(map(str,sorted(terminal['refs']))),'判定依據':proof})
        items.append(new)
        current_keys.add((lay,category))
    return items

THICKNESS_CHAIN_RULE='連續膜厚處理項目沿用（同訂單／同批號）'
THICKNESS_CATEGORIES={'膜厚不足','膜厚過高','膜厚異常（方向未註明）'}
FRONT_UNKNOWN_LAYERS={'正面（層別未明）','塗層未確認'}

def apply_thickness_retry_chain(items,event,src,detail,materials):
    """Continue the previously located thickness treatment scope when a retry
    records the same generic front-film defect but cannot independently name
    its layer. Both prior layers may remain treatment targets. No claim of
    independent layer nonconformance is made on the later retry."""
    contexts=linked_ng_contexts(event,src,detail,materials,allowed_results=('NG',UNKNOWN,'OK'))
    if not contexts or any(pd.isna(x['試塗序次']) for x in items): return items
    for n,prev,nxt in consecutive_same_batch(contexts):
        prior=[x for x in items if x['試塗序次']==n]
        current=[x for x in items if x['試塗序次']==n+1]
        if prev['result']!='NG' and not any(x['層別判定'] in (THICKNESS_CHAIN_RULE,IMPROVEMENT_RULE) for x in prior): continue
        if not prior or not (measured(nxt['text']) or nxt['result']=='NG'): continue
        if any(x['異常塗層'] not in ('面漆','底漆') or x['異常內容'] not in THICKNESS_CATEGORIES for x in prior): continue
        categories={x['異常內容'] for x in prior}
        if len(categories)!=1: continue
        category=next(iter(categories))
        if category=='膜厚異常（方向未註明）': continue
        # Explicit different direction, new defect or new named layer takes priority.
        # For a repeated same-direction, unlocated front thickness issue, retain the
        # prior treatment scope even when both layers were initially identified.
        unresolved=[x for x in current if x['異常塗層'] in FRONT_UNKNOWN_LAYERS and x['異常內容'] in (category,'膜厚異常（方向未註明）')]
        if any(x['異常內容'] in THICKNESS_CATEGORIES and x not in unresolved for x in current): continue
        if not unresolved: continue
        if nxt['result']=='OK': continue
        if not FOLLOWUP.search(prev['text']) and not FOLLOWUP.search(nxt['text']) and not re.search(r'調整|調高|調降|線速|膜厚',nxt['text']): continue
        # If the new text explicitly states another layer/process as the problem,
        # do not inherit instead of that evidence.
        acts=action_records(nxt['text'],materials)
        prior_layers={x['異常塗層'] for x in prior}
        if any(l in ('面漆','底漆','背面漆','背底漆') and l not in prior_layers for l,_ in acts): continue
        raw='；'.join(dict.fromkeys(x['判定依據'] for x in unresolved))
        for old in unresolved: items.remove(old)
        for original in { (x['異常塗層'],x['異常內容']):x for x in prior }.values():
            new=original.copy()
            new.update({'試塗序次':n+1,'試塗階段':f'第{n+1}次','試塗結果':nxt['result'],
                        '層別判定':THICKNESS_CHAIN_RULE,'異常角色':'同一膜厚問題延續處理（非本次獨立分層驗證）',
                        '關聯異常':f'第{prev["raw_n"]}次{original["異常塗層"]}：{category}',
                        '同段處置紀錄':'；'.join(dict.fromkeys(x['同段處置紀錄'] for x in unresolved if norm(x['同段處置紀錄']))),
                        '調整對象':'；'.join(dict.fromkeys(l for l,_ in acts)),
                        '匹配詞':'；'.join(dict.fromkeys(x['匹配詞'] for x in unresolved)),
                        '原始列號':', '.join(map(str,sorted(nxt['refs']))),
                        '判定依據':f'{THICKNESS_CHAIN_RULE}；第{prev["raw_n"]}次已定位{original["異常塗層"]}：{category}；第{nxt["raw_n"]}次仍記錄同方向／未指明方向的正面膜厚異常；延續前次處理層別，不能證明各層當次獨立NG。當次原文與判定：{raw}；前次依據：{original["判定依據"]}'})
            items.append(new)
    return items

GENERIC_FILM_RETRY=re.compile(r'(?:調整|調高|調低|調降|提高|降低|增加|減少)\s*(?:(?:正面|面漆|底漆|面底漆|正面底漆|總)\s*)?膜厚[^,，。;；/\n]{0,12}(?:再試(?:塗|一次)|重試)',re.I)

def generic_ng_film_target(segment,nominals,front,rear):
    """An explicit NG and thickness retry + paired actual readings supports a
    working layer/direction diagnosis, not a new tolerance or proven root cause."""
    action=GENERIC_FILM_RETRY.search(segment)
    if not action or not front or rear or len(nominals)!=1: return None
    if re.search(r'若|假如|預計|預定|無需|不需|不用|不必|勿',segment[max(0,action.start()-12):action.start()]): return None
    readings=front_paired_measurements(segment)
    if not readings: return None
    noms=next(iter(nominals)); candidates=[]
    for i,lay in enumerate(('面漆','底漆')):
        nominal=noms[i]
        if nominal<=0: return None
        diffs=[(pair[i]-nominal)/nominal for pair in readings]
        if all(d>=PRIMER_INFERENCE_SHORTFALL for d in diffs): candidates.append((lay,'膜厚過高',i))
        elif all(d<=-PRIMER_INFERENCE_SHORTFALL for d in diffs): candidates.append((lay,'膜厚不足',i))
    if len(candidates)!=1: return None
    lay,category,i=candidates[0]
    # Do not contradict a named correction layer or direction.
    if '面漆' in action.group() and lay!='面漆' or '底漆' in action.group() and lay!='底漆': return None
    if re.search(r'調高|提高|增加',action.group()) and category!='膜厚不足': return None
    if re.search(r'調低|調降|降低|減少',action.group()) and category!='膜厚過高': return None
    values='；'.join(f'總膜厚{a+b:g}−底漆{b:g}=面漆{a:g}um' for a,b in readings)
    proof=f'本次明示NG及{action.group()}；名目面漆{noms[0]:g}+底漆{noms[1]:g}um；{values}；依唯一明顯偏離的塗層推定{lay}{category}；不代表規格上下限或已確認根因。'
    return lay,category,action.group(),proof

def historical_surface_retry_items(event,src,items,materials,observations):
    """Dated rejected surface history is a retry PURPOSE only, not a new-batch defect.
    Later reconciliation prefers the actually linked previous diagnosis."""
    if not norm(event.get('訂單號碼','')) or re.search(r'衝突|矛盾|跨PASS',norm(event.get('確認事項',''))): return []
    new=[]
    for _,r in src.iterrows():
        if not bool(r.get('計入試塗停機',True)): continue
        text=norm(r[REMARK]); segments=fault_segments(text)
        if not segments or segments[0][0] is not None: continue
        header=segments[0][1]
        if not header: continue
        for hm in HISTORICAL_TRIAL.finditer(header):
            historical=hm.group()
            if not FAULT_RE[SURFACE_UNKNOWN].search(historical): continue
            date_match=re.search(r'(\d{1,2})\s*[/月]\s*(\d{1,2})',historical)
            if not date_match: continue
            first=next(((n,seg) for n,seg in segments if n is not None),None)
            if not first or first[0]!=1: continue
            ref=str(r['原始列號'])
            om=json.loads(r.get('原始次序對照') or '{}') if isinstance(r.get('原始次序對照'),str) else {}
            n=om.get('1',1)
            if observations.get((event['事件編號'],n))!='NG' or not GENERIC_FILM_RETRY.search(first[1]): continue
            actual=[x for x in items if x['試塗序次']==n and x['原始列號']==ref]
            if any(x['異常內容'] in SURFACE_CATEGORIES for x in actual): continue
            targets={x['異常塗層'] for x in actual if x['異常內容'] in THICKNESS_CATEGORIES and x['異常塗層'] in ('面漆','底漆')}
            direct=re.search(r'(?:背面底漆|背底漆|正面底漆|面底漆|底漆|正面漆|面漆)\s*表面',historical)
            lay=layer_name(direct.group()[:-2].strip()) if direct else next(iter(targets)) if len(targets)==1 else '塗層未確認'
            code,batch=materials.get(lay,('',''))
            if lay=='面漆':
                bs={b for b,c in batch_pairs(text) if c==code}; batch=next(iter(bs)) if len(bs)==1 else ''
            proof=f'原文前次退料：{historical}；本次第1次NG並調整膜厚再試；前次表面問題為再試目的，非新批號已確認表面NG。'
            if lay in ('面漆','底漆') and not direct: proof+=f'暫依本次膜厚處理層{lay}歸類再試目的；非表面缺陷根因。'
            new.append({'事件編號':event['事件編號'],'試塗序次':n,'試塗階段':f'第{n}次','試塗結果':'NG','案件最終判定':event.get('最終試塗結果',UNKNOWN),'生產判定':event.get('生產判定',UNKNOWN),'異常塗層':lay,'層別判定':FINAL_REASON_RULE,'塗料代碼':code,'塗料批號':batch,'異常內容':SURFACE_UNKNOWN,'異常角色':'前次異常再試目的（新批號；非本次表面NG證據）','關聯異常':historical,'同段處置紀錄':GENERIC_FILM_RETRY.search(first[1]).group(),'調整對象':lay if lay!='塗層未確認' else '調整對象未確認','匹配詞':historical,'原始列號':ref,'判定依據':proof,'_history_md':(int(date_match.group(1)),int(date_match.group(2))),'_explicit_layer':bool(direct)})
    return new

def reconcile_historical_surface(history,rows,events):
    """Resolve the prior dated order/paint episode without merging its trial count or batch."""
    byid={r['事件編號']:r for _,r in events.iterrows()}
    for item in history:
        md=item.pop('_history_md'); explicit=item.pop('_explicit_layer')
        ev=byid[item['事件編號']]; day=pd.to_datetime(ev[DATE],errors='coerce')
        if not explicit and pd.notna(day):
            try:
                old=pd.Timestamp(year=day.year,month=md[0],day=md[1])
                if old.normalize()>day.normalize(): old=old.replace(year=old.year-1)
            except ValueError: old=pd.NaT
            if pd.notna(old):
                ids={eid for eid,p in byid.items() if eid!=item['事件編號'] and p['訂單號碼']==ev['訂單號碼'] and p['面漆代碼']==ev['面漆代碼'] and p['PASS類別']==ev['PASS類別'] and pd.notna(pd.to_datetime(p[DATE],errors='coerce')) and pd.to_datetime(p[DATE],errors='coerce').normalize()==old}
                prior=[x for x in rows if x['事件編號'] in ids and x['異常內容'] in SURFACE_CATEGORIES and x['異常塗層'] in ('面漆','底漆','背底漆','背面漆') and x['試塗結果']=='NG' and x['層別判定'] not in (FINAL_REASON_RULE,IMPROVEMENT_RULE) and pd.notna(x['試塗序次'])]
                layers={x['異常塗層'] for x in prior}
                if len(layers)==1:
                    lay=next(iter(layers)); item['異常塗層']=lay
                    item['塗料代碼']=norm(ev.get('面漆代碼' if lay=='面漆' else '底漆代碼','')) if lay in ('面漆','底漆') else ''
                    item['塗料批號']='' # never reuse previous batch number
                    item['判定依據']=item['判定依據'].split('暫依本次膜厚處理層')[0]+f'已連結{old:%Y-%m-%d}同訂單、同面漆、同PASS之前次NG紀錄；前次判定層別：{lay}；本次僅為再試目的。'
        if not any(x['事件編號']==item['事件編號'] and x['試塗序次']==item['試塗序次'] and x['異常塗層']==item['異常塗層'] and x['異常內容']==item['異常內容'] for x in rows):
            rows.append(item)
    return rows

# A previously produced coil's defect is the reason for the recoat, not a
# defect measured in the current ordinal. Retain the original note in audit.
RECOAT_ORIGIN_RE=re.compile(r'因\s*[A-Z0-9]{7,16}\s*(?:膜厚|色差|表面(?:樣態|品質)|光澤)[^,，。;；/\n()]{0,35}?(?:烤品|品保|工程師|課長|現場)?\s*(?:指示|要求|通知|決定)\s*(?:再)?試覆塗[^,，。;；/\n()]*',re.I)
SKIP_REAR_RE=re.compile(r'背面(?:漆|底漆)?\s*(?:不再|不予|不需|無需|無須|免|取消|停止|不)(?:進行)?(?:覆塗|試塗|再試|重塗)|(?:取消|停止)\s*背面(?:覆塗|試塗)',re.I)
FRONT_ONLY_RE=re.compile(r'(?:僅|只|單獨)(?:做|試塗|覆塗)?\s*正面|正面(?:單獨|僅|只)(?:試塗|覆塗)',re.I)

def retry_purpose_contexts(event,src,detail):
    """Use existing event/ordinal links; no new event merging or batch guesses."""
    if detail is None or detail.empty: return {}
    top=norm(event.get('面漆代碼',''))
    if not top or ' / ' in top or re.search(r'衝突|矛盾|跨PASS|承接來源待確認|批號變更|底漆代碼不一致',norm(event.get('確認事項',''))): return {}
    if norm(event.get('PASS類別','')).startswith('跨PASS'): return {}
    contexts={}
    for n,h in detail[detail['事件編號'].eq(event['事件編號'])].groupby('試塗序次'):
        if pd.isna(n) or len(h)!=1: continue
        r=h.iloc[0]; raw_n=pd.to_numeric(r.get('原始試塗序次',n),errors='coerce')
        if pd.isna(raw_n): continue
        fragments=re.split(r'Excel列(\d+)[:：]',norm(r.get('原始片段','')))
        refs={int(fragments[i]) for i in range(1,len(fragments),2)}
        if not refs: continue
        source=src[src['原始列號'].isin(refs)]
        if len(source)!=len(refs): continue
        text='\n'.join(fragments[i] for i in range(2,len(fragments),2))
        if not text: continue
        batches=set(); dates=set(); passes=set(); valid=True; source_tops=set()
        for _,rr in source.iterrows():
            t=norm(rr[REMARK]); codes={c for c in paint_codes(t)[1].split(' / ') if c}
            if codes and codes!={top}: valid=False; break
            source_tops.update(codes)
            bs={b for b,c in batch_pairs(t) if c==top}; all_bs=batch_ids(t)
            if all_bs and not bs: valid=False; break
            if bs: batches.add(' + '.join(sorted(bs)))
            pn=pass_info(t)[0]
            if pn: passes.add(pn)
            if pd.notna(rr[DATE]): dates.add(pd.Timestamp(rr[DATE]).normalize())
        if not valid or len(batches)>1 or len(passes)>1 or len(dates)>1: continue
        contexts[int(n)]={'raw_n':int(raw_n),'result':r['紀錄結果'],'refs':refs,'text':text,'batches':batches,'dates':dates,'passes':passes,'tops':source_tops}
    return contexts

def apply_explicit_ok_retry_purpose(items,event,src,detail,materials):
    """An explicitly OK repeat still consumes a trial to solve prior problems.
    Works for missing batch and mixed front/rear scopes using linked actual
    ordinals, but never carries a rear defect into an explicitly front-only retry."""
    contexts=retry_purpose_contexts(event,src,detail)
    selected=pd.to_numeric(event.get('採用試塗次序'),errors='coerce')
    for n,prev in sorted(contexts.items()):
        nxt=contexts.get(n+1)
        if not nxt or prev['raw_n']+1!=nxt['raw_n'] or nxt['result']!='OK': continue
        if prev['batches'] and nxt['batches'] and prev['batches']!=nxt['batches']: continue
        if prev['passes'] and nxt['passes'] and prev['passes']!=nxt['passes']: continue
        if prev['dates'] and nxt['dates'] and prev['dates']!=nxt['dates']: continue
        same_source=bool(prev['refs'] & nxt['refs'])
        if not same_source and not (norm(event.get('訂單號碼','')) or (prev['tops'] and nxt['tops'] and CONT.search(' '.join(src.loc[src['原始列號'].isin(nxt['refs']),REMARK].astype(str))))): continue
        prior=[x for x in items if x['試塗序次']==n]
        if not prior: continue
        if prev['result']=='NG':
            if not FOLLOWUP.search(prev['text']): continue
        elif prev['result']=='OK':
            if not any(x['層別判定'] in (FINAL_REASON_RULE,IMPROVEMENT_RULE) for x in prior) or (pd.notna(selected) and selected<=n): continue
        else: continue
        # A finished/returned episode is not a retry; historical rejects were removed upstream.
        if re.search(r'退料|暫緩投產|停止試塗|換色生產',current_trial_text(prev['text'])): continue
        # Confirm explicit OK rather than a conditional approval.
        if re.search(r'(?<![A-Z])NG(?![A-Z])|不合格|不符|品質疑慮|待確認',nxt['text'],re.I) or QUALITY_RECHECK.search(nxt['text']): continue
        current=[x for x in items if x['試塗序次']==n+1]
        oldkeys={(x['異常塗層'],x['異常內容']) for x in prior}
        currentkeys={(x['異常塗層'],x['異常內容']) for x in current}
        if currentkeys-oldkeys: continue
        rear_stopped=bool(SKIP_REAR_RE.search(prev['text']) or SKIP_REAR_RE.search(nxt['text']) or FRONT_ONLY_RE.search(nxt['text']))
        for original in prior:
            lay,category=original['異常塗層'],original['異常內容']
            if (lay,category) in currentkeys: continue
            if lay.startswith('背'):
                if rear_stopped or not MEK_REAR_RE.search(nxt['text']) and not re.search(r'背面\s*(?:E\s*[:=]|(?:再)?(?:試塗|覆塗))',nxt['text'],re.I): continue
            elif lay not in ('面漆','底漆'): continue
            # Clear source-based pairing: a missing batch stays missing.
            batch=next(iter(nxt['batches'])) if lay=='面漆' and len(nxt['batches'])==1 else ''
            action='；'.join(a for _,a in action_records(prev['text'],materials))
            proof=(f'{FINAL_REASON_RULE}；已連結同一試塗案件第{prev["raw_n"]}次與第{nxt["raw_n"]}次，'
                   f'前次原始列{",".join(map(str,sorted(prev["refs"])))}：{lay}{category}；明示再試／延續改善；'
                   f'本次原始列{",".join(map(str,sorted(nxt["refs"])))}：結果OK。'
                   '本次計入異常相關試塗，非本次新增NG；'+('背面已指示不覆塗，不沿用背面異常；' if rear_stopped else '')+
                   '批號缺漏不補造；前次判定依據：'+original['判定依據'])
            new=original.copy()
            new.update({'試塗序次':n+1,'試塗階段':f'第{n+1}次','試塗結果':'OK','層別判定':FINAL_REASON_RULE,
                        '異常角色':'前次異常再試目的（本次OK，非本次NG）','關聯異常':f'第{prev["raw_n"]}次：{category}',
                        '塗料批號':batch,'同段處置紀錄':('延續前次'+action+'；' if action else '')+'改善後OK',
                        '調整對象':lay,'匹配詞':'前次異常／本次OK（再試目的）','原始列號':', '.join(map(str,sorted(nxt['refs']))),'判定依據':proof})
            items.append(new); currentkeys.add((lay,category))
    return items

def extract_faults(events, links, detail=None):
    """One event × observed attempt × layer × specific defect; unresolved ordinal is not a counted attempt."""
    rows=[]; assessments=[]; history=[]
    observations={} if detail is None else {(r['事件編號'],r['試塗序次']):r['紀錄結果'] for _,r in detail.iterrows()}
    for _,event in events.iterrows():
        eid=event['事件編號']; src=links[links['事件編號'].eq(eid)]; materials=layer_materials(event,src); items=[]
        observed=sorted(int(n) for e,n in observations if e==eid and pd.notna(n))
        last=observed[-1] if observed else None
        event_nominals=set().union(*(front_nominal_pairs(t) for t in src[REMARK]))
        for _,r in src.iterrows():
            if not bool(r.get('計入試塗停機',True)): continue
            scope_layer=single_trial_layer(r[REMARK],materials,src)
            row_nominals=front_nominal_pairs(r[REMARK])
            if not row_nominals and len(event_nominals)==1 and ' / ' not in materials['面漆'][0]:
                row_nominals=event_nominals
            ordinal_map=json.loads(r.get('原始次序對照') or '{}') if isinstance(r.get('原始次序對照'),str) else {}
            for n,segment0 in fault_segments(current_trial_text(r[REMARK])):
                if n is not None and str(n) in ordinal_map: n=ordinal_map[str(n)]
                if n is None and pd.notna(r.get('推定試塗序次')): n=int(r['推定試塗序次'])
                segment=re.sub(r'試塗\s*\([^)]*\)', '', segment0, flags=re.I)
                if not re.match(r'\s*(?:第\s*'+NUM+r'\s*次|試(?:塗)?\s*\d+)',segment,re.I):
                    segment=RECOAT_ORIGIN_RE.sub('',segment)
                segment=re.sub(r'因第\s*\d+\s*pass[^。\n)]*', '', segment, flags=re.I)
                segment=re.sub(r'\d{1,2}/\d{1,2}試塗[^,，。\n]*退料','',segment)
                # A final header summary is not an extra numbered trial. Link only to corroborating last-trial evidence below.
                # Split the header at the final-result marker so earlier background does not become a final defect.
                pieces=[(n, '第'+str(n)+'次' if n is not None else '次序未註明',segment)]
                if n is None or (n is not None and not re.match(r'\s*(?:第\s*'+NUM+r'\s*次|試(?:塗)?\s*\d+)',segment,re.I)):
                    final=re.search(r'(?:最終試塗結果|試塗最終結果)\s*[:：]?',segment)
                    if final: pieces=[(None,'次序未註明',segment[:final.start()]),(None,'最終試塗（次序待核對）',segment[final.start():])]
                for trial,stage,seg in pieces:
                    front=bool(materials['面漆'][0] or scope_layer=='面漆')
                    rear=bool(materials['背底漆'][0] or materials['背面漆'][0] or MEK_REAR_RE.search(seg))
                    recorded_actions=action_records(seg,materials)
                    action=[a for _,a in recorded_actions]
                    adjustment_targets=list(dict.fromkeys(l for l,_ in recorded_actions))
                    for am in re.finditer(r'(?:調整|調高|調降|更換|添加|關閉|移除|清洗|檢修|加設|退料|暫緩投產|同意生產|同意投產)[^,，。;；/\n&、]{0,38}',seg):
                        a=am.group().strip(' )]');
                        if a not in action: action.append(a)
                    for clause in re.split(r'[,，。;；\n/&]+',seg):
                        clause=clause.strip()
                        if not clause or re.match(r'^(?:物性\s*:|用途\s*:|若|假如|預計)',clause): continue
                        if trial is None and stage=='次序未註明' and re.search(r'因生產時|因生產訂單|因前次生產|前一班[^,，]*缺陷|\d{1,2}/\d{1,2}試塗.*退料',clause): continue
                        if '彎曲' in clause and 'NG' not in clause: continue
                        matches=[]
                        for category,pattern in FAULT_RE.items():
                            for m in pattern.finditer(clause):
                                before=clause[:m.start()]; tail=clause[m.end():]
                                if re.search(r'(?:無|沒有|未出現|未發現|未見|無明顯|未有)[^,，。;；]{0,7}$',before): continue
                                if re.match(r'\s*(?:OK|正常|符合|已改善|消失|可接受)',tail,re.I): continue
                                if category in SURFACE_DEFECTS and re.search(r'龜裂\s*\d+T|脫漆\s*\d+T',clause,re.I) and 'NG' not in clause: continue
                                # Do not let a preceding measured property steal another property's defect.
                                # E.g. 光澤24.4GU(膜厚不足NG) is not 光澤不足.
                                if category.startswith('光澤') and re.search(r'膜厚|色差|黏度|粘度|底漆',m.group()): continue
                                if category.startswith('膜厚') and re.search(r'光澤|色差|黏度|粘度',m.group()): continue
                                if category=='光澤過高' and re.search(r'勿超過|不得超過|不可超過|上限勿',m.group()): continue
                                if category=='刮傷' and re.search(r'是否可覆蓋|試覆塗前一班|因生產時',clause): continue
                                if category=='輥痕' and re.search(r'前一班輥痕缺陷|因生產訂單',clause): continue
                                matches.append((category,m))
                        for category,m in matches:
                            ls=list(LAYER_RE.finditer(clause[:m.end()])); layer='塗層未確認'; inferred=False
                            if ls:
                                near=ls[-1]; gap=clause[near.end():m.start()]
                                if near.start()<=m.start() and len(gap)<=32 and not ADJUST_GAP.search(gap) and not re.search(r'確認|量測',gap):
                                    layer=layer_name(near.group())
                                    if re.search(r'導致|造成|、',gap): inferred=True
                            # Find known full/short paint code next to the defect, even on multi-layer trials.
                            if layer=='塗層未確認':
                                before=clause[:m.start()]
                                hits=[]
                                for lay,(codes,_) in materials.items():
                                    for code in codes.split(' / '):
                                        if code and re.search(r'(?:'+re.escape(code)+r'|(?<![A-Z0-9])'+re.escape(code[-4:])+r')[^,，。;；/\n]{0,12}$',before,re.I): hits.append(lay)
                                if len(set(hits))==1 and not ADJUST_GAP.search(before[-20:]): layer=hits[0]; inferred=True
                            if category=='光澤異常（方向未註明）' and '正面光澤' in m.group(): layer='正面（層別未明）'; inferred=False
                            if category==SURFACE_UNKNOWN and layer=='塗層未確認' and trial is not None and re.search(r'正面漆[A-Z0-9]*\s*表面樣態不佳',r[REMARK],re.I): layer='面漆'; inferred=True
                            if category in PROCESS_FAULTS: layer='製程因素'; inferred=False
                            if layer=='塗層未確認' and scope_layer and not ls and not re.search(r'爐溫|線速|設備|輥輪|導板|水壓',clause) and category not in ('MEK耐溶劑異常','鉛筆硬度異常','物性異常（項目未註明）','塗料不相容'):
                                layer=scope_layer; inferred=True
                            if category in ('膜厚不足','膜厚過高','膜厚異常（方向未註明）') and re.search(r'正面(?:漆)?總膜厚',clause): layer='正面（層別未明）'; inferred=False
                            targets=[(layer,inferred)]
                            if category not in PROCESS_FAULTS and re.search(r'正背面|正[、及與和]背面|正面[及與和]背面',clause[:m.start()]):
                                targets=[('面漆' if scope_layer=='面漆' else '正面（層別未明）',scope_layer=='面漆'),('背面（層別未明）',False)]
                            elif category not in PROCESS_FAULTS and layer!='塗層未確認' and len(ls)>=2 and re.fullmatch(r'\s*(?:及|與|和|跟|並)\s*',clause[ls[-2].end():ls[-1].start()]):
                                targets=list(dict.fromkeys([(layer_name(ls[-2].group()),False),(layer,inferred)]))
                            # Front-side result is not automatically top coat unless there is a unique top-coat test scope.
                            targets=[('面漆',True) if lay=='正面（層別未明）' and scope_layer=='面漆' and category not in ('膜厚不足','膜厚過高') else (lay,inf) for lay,inf in targets]
                            targets,surface_evidence=surface_coat_rule(category,clause,m,seg,materials,scope_layer,targets)
                            # Intercoat incompatibility is not evidence identifying a single defective coat.
                            if category=='塗料不相容' and len({layer_name(x.group()) for x in LAYER_RE.finditer(clause[:m.end()])})>=2:
                                targets=[('塗層未確認',False)]
                            if category=='MEK耐溶劑異常':
                                if re.search(r'未見底漆|不見底漆|沒有見底漆|無見底漆|未脫漆|無脫漆',m.group()) or re.search(r'若|假如|預計|目標|標準|要求|規格|需達|至少|不得|確認是否|待測|再測|未測',clause[:m.start()]): continue
                                # MEK150下見底漆 is topcoat failure, not a primer failure.
                                mt=next((x for x in mek_item_records(clause,front,rear) if x[1]=='NG' and x[2]==m.group()),None)
                                if mt and mt[0]!='塗層未確認':
                                    explicit=bool(DIRECT_FAULT_LABEL.search(clause[:m.start()]))
                                    targets=[(mt[0],not explicit)]
                                    surface_evidence='MEK試驗露出下層底漆，歸於被測面漆；非底漆本身NG' if '見底漆' in m.group() and mt[0]=='面漆' else '依MEK試驗項目及塗層範圍判定'
                                elif mt:
                                    targets=[('塗層未確認',False)]
                            thickness_evidence=''; thickness_inferred=False; paired_targets=None
                            if category in ('膜厚不足','膜厚過高') and (trial is not None or event.get('試塗次數')==1) and not stage.startswith('最終') and len(targets)==1 and (targets[0][1] or targets[0][0] in ('塗層未確認','正面（層別未明）')):
                                paired_targets,thickness_evidence=paired_front_thickness_targets(category,seg,clause,m,row_nominals,front,rear)
                                if paired_targets is not None:
                                    targets=paired_targets or [('正面（層別未明）',False)]
                                    thickness_inferred=bool(paired_targets)
                                elif category=='膜厚不足' and (not rear or re.search(r'正面(?:漆)?\s*$',clause[:m.start()])):
                                    override,thickness_evidence=nominal_primer_shortage(seg,clause,m,row_nominals)
                                    if override is not None:
                                        targets=[(override,override=='底漆')]
                                        thickness_inferred=override=='底漆'
                                    else:
                                        thickness_evidence=''
                            causal=list(re.finditer(r'導致|造成|引起|致使',clause)); role='異常現象'; related=[]
                            for cm in causal:
                                if m.end()<=cm.start():
                                    role='紀錄所述原因'; related.extend(k for k,mm in matches if mm.start()>=cm.end())
                                elif m.start()>=cm.end():
                                    related.extend(k for k,mm in matches if mm.end()<=cm.start())
                            if thickness_inferred: role=THICKNESS_INFERENCE_ROLE
                            if category==SURFACE_UNKNOWN and any(k in SURFACE_DEFECTS for k,_ in matches): continue
                            for lay,inf in targets:
                                t=trial; stg=stage
                                if t is None and event.get('試塗次數')==1 and stage!='最終試塗（次序待核對）': t=1; stg='第1次（單次推定）'
                                status=observations.get((eid,t),UNKNOWN)
                                if t==1 and status==UNKNOWN: status=event.get('首次試塗結果',UNKNOWN)
                                if t is None and stage.startswith('最終'): status=event.get('最終試塗結果',UNKNOWN)
                                code,batch=materials.get(lay,('',''))
                                if lay=='面漆':
                                    source_batches={b for b,c in batch_pairs(r[REMARK]) if c==code}
                                    if len(source_batches)==1: batch=next(iter(source_batches))
                                items.append({'事件編號':eid,'試塗序次':t if t else np.nan,'試塗階段':stg,'試塗結果':status,'案件最終判定':event.get('最終試塗結果',UNKNOWN),'生產判定':event.get('生產判定',UNKNOWN),'異常塗層':lay,'層別判定':'合理推定' if inf else '未確認' if '未明' in lay or lay=='塗層未確認' else '明示／製程','塗料代碼':code,'塗料批號':batch,'異常內容':category,'異常角色':role,'關聯異常':' / '.join(dict.fromkeys(related)),'同段處置紀錄':' / '.join(action),'調整對象':' / '.join(adjustment_targets),'匹配詞':m.group(),'原始列號':str(r['原始列號']),'判定依據':clause+(' ｜ '+thickness_evidence if thickness_evidence else '')+(' ｜ '+surface_evidence if surface_evidence else '')})
                    # An OK trial may have an explicitly directed quality correction.
                    # Measurements alone never generate a fault; directional correction and production approval are required.
                    t=trial if trial is not None else (1 if event.get('試塗次數')==1 and not stage.startswith('最終') else None)
                    status=observations.get((eid,t),UNKNOWN)
                    if t==1 and status==UNKNOWN: status=event.get('首次試塗結果',UNKNOWN)
                    if t is not None and status=='OK' and not re.search(r'結果衝突|結果矛盾|次數與結果矛盾',norm(event.get('確認事項',''))):
                        for lay,category,raw,evidence in ok_release_thickness_items(seg,row_nominals,front,rear):
                            if any(x['試塗序次']==t and x['異常塗層']==lay and x['異常內容'].startswith('膜厚') for x in items): continue
                            code,batch=materials.get(lay,('',''))
                            if lay=='面漆':
                                source_batches={b for b,c in batch_pairs(r[REMARK]) if c==code}
                                if len(source_batches)==1: batch=next(iter(source_batches))
                            items.append({'事件編號':eid,'試塗序次':t,'試塗階段':'第'+str(t)+'次','試塗結果':'OK','案件最終判定':event.get('最終試塗結果',UNKNOWN),'生產判定':event.get('生產判定',UNKNOWN),'異常塗層':lay,'層別判定':OK_ADJUST_RULE,'塗料代碼':code,'塗料批號':batch,'異常內容':category,'異常角色':'OK調整改善項目（不計NG）','關聯異常':'','同段處置紀錄':' / '.join(action) or raw+'後直接生產','調整對象':lay,'匹配詞':raw,'原始列號':str(r['原始列號']),'判定依據':evidence})
                    if t is not None and status=='NG' and not stage.startswith('最終') and not any(x['試塗序次']==t and x['異常內容'] in THICKNESS_CATEGORIES for x in items):
                        diag=generic_ng_film_target(seg,row_nominals,front,rear)
                        if diag:
                            lay,category,raw,evidence=diag
                            code,batch=materials.get(lay,('',''))
                            if lay=='面漆':
                                source_batches={b for b,c in batch_pairs(r[REMARK]) if c==code}
                                if len(source_batches)==1: batch=next(iter(source_batches))
                            items.append({'事件編號':eid,'試塗序次':t,'試塗階段':f'第{t}次','試塗結果':'NG','案件最終判定':event.get('最終試塗結果',UNKNOWN),'生產判定':event.get('生產判定',UNKNOWN),'異常塗層':lay,'層別判定':'合理推定','塗料代碼':code,'塗料批號':batch,'異常內容':category,'異常角色':THICKNESS_INFERENCE_ROLE,'關聯異常':'','同段處置紀錄':raw,'調整對象':lay,'匹配詞':raw,'原始列號':str(r['原始列號']),'判定依據':evidence})
                    if t is not None and status=='NG':
                        for lay,category,related,evidence in mek_thickness_inference(seg,row_nominals,front,rear):
                            if any(x['試塗序次']==t and x['異常塗層']==lay and x['異常內容'].startswith('膜厚') for x in items): continue
                            code,batch=materials.get(lay,('',''))
                            if lay=='面漆':
                                source_batches={b for b,c in batch_pairs(r[REMARK]) if c==code}
                                if len(source_batches)==1: batch=next(iter(source_batches))
                            items.append({'事件編號':eid,'試塗序次':t,'試塗階段':'第'+str(t)+'次','試塗結果':status,'案件最終判定':event.get('最終試塗結果',UNKNOWN),'生產判定':event.get('生產判定',UNKNOWN),'異常塗層':lay,'層別判定':'合理推定','塗料代碼':code,'塗料批號':batch,'異常內容':category,'異常角色':THICKNESS_INFERENCE_ROLE,'關聯異常':related,'同段處置紀錄':' / '.join(action),'調整對象':' / '.join(adjustment_targets),'匹配詞':'同次MEK／膜厚實測／調整紀錄','原始列號':str(r['原始列號']),'判定依據':evidence})
        # Explicit final deviation with approval belongs to the documented terminal attempt.
        # An earlier NG is not a valid substitute for the terminal summary.
        rc=pd.to_numeric(event.get('試塗次數'),errors='coerce')
        chosen=pd.to_numeric(event.get('採用試塗次序'),errors='coerce')
        source_headers={str(r['原始列號']):final_release_headers(current_trial_text(r[REMARK])) for _,r in src.iterrows()}
        terminal_known=pd.notna(rc) and (pd.isna(chosen) or chosen==rc) and (rc==last or (last is not None and rc==last+1 and '調整再試' in norm(event.get('次數判定依據',''))) or (rc==last+1 if last is not None and norm(event.get('次數判定依據','')).startswith('人工確認') else False))
        mapped=[]
        if terminal_known and event.get('生產判定') in ('特採投產','可投產') and not re.search(r'矛盾|衝突',norm(event.get('確認事項',''))):
            for item in items:
                hdrs=source_headers.get(item['原始列號'],[])
                if not pd.isna(item['試塗序次']) or not item['試塗階段'].startswith('最終') or not any(item['匹配詞'] in h for h in hdrs): continue
                item.update({'試塗序次':int(rc),'試塗階段':f'第{int(rc)}次','試塗結果':'NG','判定依據':item['判定依據']+' ｜ '+FINAL_RELEASE_RULE+'；'+ '；'.join(hdrs),'異常角色':'最終明示不符標準（同意生產不等於合格）','同段處置紀錄':'客戶／權責人員同意生產'})
                mapped.append(item)
            # Carry the immediately preceding explicitly stated retry purpose, even if batch
            # is unrecorded, but only within the same original note and no changed material.
            for item in list(items):
                if not mapped or item['試塗序次']!=rc-1 or item['異常塗層'] not in ('面漆','底漆','背底漆') or item['異常內容'] not in THICKNESS_CATEGORIES or item['試塗結果']!='NG': continue
                if not any(x['原始列號']==item['原始列號'] for x in mapped): continue
                rr=src[src['原始列號'].astype(str).eq(item['原始列號'])]
                if len(rr)!=1: continue
                prev=[seg for n0,seg in fault_segments(current_trial_text(rr.iloc[0][REMARK])) if n0==rc-1]
                if len(prev)!=1 or not RETRY.search(prev[0]) or not re.search(r'調整膜厚|增加膜厚|提高膜厚|降低膜厚|加厚',prev[0]): continue
                if CHANGE.search(prev[0]) or ' / ' in materials['面漆'][0] or any(x['試塗序次']==rc and x['異常塗層']==item['異常塗層'] and x['異常內容']==item['異常內容'] for x in items): continue
                new=item.copy()
                new.update({'試塗序次':int(rc),'試塗階段':f'第{int(rc)}次','試塗結果':'NG','層別判定':FINAL_REASON_RULE,'異常角色':'前次異常再試目的（非本次膜厚NG證據）','關聯異常':f'第{int(rc)-1}次：'+item['異常內容'],'同段處置紀錄':'調整膜厚再試；同意生產','判定依據':'同一原始備註明示調整膜厚再試；僅記錄再試目的，不判定末次膜厚仍不合格。前次依據：'+item['判定依據']})
                items.append(new)
        contexts=linked_ng_contexts(event,src,detail,materials)
        items=apply_primer_surface_chain(items,event,src,detail,materials,contexts)
        items=apply_defect_continuity(items,event,materials,contexts)
        items=apply_thickness_retry_chain(items,event,src,detail,materials)
        items=apply_intermediate_improvement(items,event,src,detail,materials)
        items=apply_accepted_retry_reason(items,event,src,detail,materials)
        items=apply_explicit_ok_retry_purpose(items,event,src,detail,materials)
        merged={}
        def merge_evidence(a,b):
            if b['層別判定']=='明示／製程' and a['層別判定']!='明示／製程':
                a['層別判定']='明示／製程'
            for col in ['原始列號','判定依據','匹配詞','關聯異常','同段處置紀錄','調整對象','異常角色']:
                a[col]=' ｜ '.join(dict.fromkeys(x for v in [a[col],b[col]] for x in str(v).split(' ｜ ') if x))
        for item in items:
            n=item['試塗序次']; k=(item['試塗階段'] if pd.isna(n) else int(n),item['異常塗層'],item['異常內容'])
            if k in merged: merge_evidence(merged[k],item)
            else: merged[k]=item
        for k in list(merged):
            if isinstance(k[0],int): continue
            match=[q for q in merged if isinstance(q[0],int) and q[1:]==k[1:]]
            # Only merge a final summary with the explicitly observed last ordinal. Never merge with first just because the defect repeats.
            if str(k[0]).startswith('最終'):
                if any(FINAL_RELEASE_RULE in x['判定依據'] for x in items) or any(source_headers.values()): continue
                match=[q for q in match if q[0]==last and (pd.isna(event.get('試塗次數')) or event.get('試塗次數')==last)]
            if len(match)==1:
                merge_evidence(merged[match[0]],merged[k]); del merged[k]
        # Generic surface descriptions in the same known attempt/layer are replaced by specific defects.
        for k in list(merged):
            if k[2]==SURFACE_UNKNOWN and any(q[:2]==k[:2] and q[2] in SURFACE_DEFECTS for q in merged):
                del merged[k]
        history.extend(historical_surface_retry_items(event,src,list(merged.values()),materials,observations))
        rows.extend(merged.values()); positive={k[1] for k in merged}
        allclean=bool(event.get('試塗次數')==1 and event.get('首次試塗結果')=='OK' and event.get('最終試塗結果')=='OK' and not merged)
        for layer in LAYERS:
            declared=single_trial_layer('',materials,src)
            assessments.append({'事件編號':eid,'異常塗層':layer,'可判定':layer in positive or (allclean and layer==declared)})
    rows=reconcile_historical_surface(history,rows,events)
    positive_keys={(x['事件編號'],x['異常塗層']) for x in rows}
    for x in assessments:
        if (x['事件編號'],x['異常塗層']) in positive_keys: x['可判定']=True
    return pd.DataFrame(rows,columns=FAULT_COLUMNS),pd.DataFrame(assessments,columns=['事件編號','異常塗層','可判定'])


def default_phase_windows(lo,hi,mode):
    a=dt.date(2023,11,15); b=dt.date(2024,1,8)
    # Historical boundaries remain stable even when upload contains only a later subset.
    return [(min(lo,a-dt.timedelta(days=1)),a-dt.timedelta(days=1)),(a,max(hi,a))] if mode=='兩階段' else [(min(lo,a-dt.timedelta(days=1)),a-dt.timedelta(days=1)),(a,b-dt.timedelta(days=1)),(b,max(hi,b))]


def manual_date(text):
    """Strict, unambiguous manual date input; blank is not an error."""
    s=str(text).strip()
    if not s: return None
    if not re.fullmatch(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',s):
        raise ValueError('日期格式：YYYY/MM/DD')
    y,m,day=map(int,re.split(r'[-/]',s)); return dt.date(y,m,day)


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


PHASE_COLORS=['#64748b','#d69a3d','#27876c']


REVIEW_SCHEMA=1


REVIEW_FIELDS=[c for c in EVENT_MAIN_COLUMNS if c not in ('事件編號',DATE)]


REVIEW_STATUS='人工確認狀態'


def review_scalar(v):
    if pd.isna(v): return None
    if isinstance(v,(np.bool_,bool)): return bool(v)
    if isinstance(v,(np.integer,int)): return int(v)
    if isinstance(v,(np.floating,float)): return float(v) if np.isfinite(v) else None
    if isinstance(v,(dt.date,dt.datetime,pd.Timestamp)): return v.isoformat()
    return str(v)


def review_keys(events,links):
    # Fingerprint source content, not Excel row number or mutable AI classifications.
    # A split, merge, source change, or indistinguishable duplicate must not inherit edits.
    fields=[DATE,'開始時間','結束時間',MIN,'停機代號說明',REMARK]
    keys={}
    for eid,g in links.groupby('事件編號',sort=False):
        payload=sorted(json.dumps([review_scalar(r.get(c)) for c in fields],ensure_ascii=False,separators=(',',':')) for _,r in g.iterrows())
        if payload: keys[str(eid)]=hashlib.sha256(('43CP|review-v1|'+json.dumps(payload,ensure_ascii=False,separators=(',',':'))).encode()).hexdigest()
    from collections import Counter
    counts=Counter(keys.values())
    return {eid:k for eid,k in keys.items() if counts[k]==1 and eid in set(events['事件編號'].astype(str))}


def review_validate(record):
    if not isinstance(record,dict) or not isinstance(record.get('fields'),dict) or type(record.get('confirmed')) is not bool: raise ValueError('確認紀錄格式錯誤')
    fields={}
    for c,v in record['fields'].items():
        if c not in REVIEW_FIELDS: raise ValueError('未知確認欄位')
        if c=='試塗次數':
            if v is not None and (type(v) not in (int,float) or not np.isfinite(v) or not 1<=v<=1000 or v%1): raise ValueError('試塗次數須為正整數')
        elif c==MIN:
            if v is not None and (type(v) not in (int,float) or not np.isfinite(v) or v<0): raise ValueError('停機時間格式錯誤')
        elif c=='納入分析':
            if type(v) is not bool: raise ValueError('納入分析格式錯誤')
        elif v is not None and (not isinstance(v,str) or len(v)>20000): raise ValueError('文字欄位格式錯誤')
        if c in ('首次試塗結果','最終試塗結果') and v not in ('OK','NG','特採','特採待確認',UNKNOWN): raise ValueError('試塗結果格式錯誤')
        if c=='生產判定' and v not in ('可投產','不投產','退料','推定退料','暫緩投產','特採投產','特採待確認',UNKNOWN): raise ValueError('生產判定格式錯誤')
        if c=='訂單類型' and v not in (NORMAL,MULTI): raise ValueError('訂單類型格式錯誤')
        if c=='資料狀態' and v not in ('已確認','待確認'): raise ValueError('資料狀態格式錯誤')
        fields[c]=v
    return {'fields':fields,'confirmed':record['confirmed'],'updated_at':str(record.get('updated_at',''))[:64]}


def review_apply(events,keys,records):
    d=events.copy(); d[REVIEW_STATUS]='系統判定'; d['人工確認']=False
    for i,r in d.iterrows():
        k=keys.get(str(r['事件編號'])); rec=records.get(k)
        if not k: d.at[i,REVIEW_STATUS]='來源識別衝突，待確認'; continue
        if not rec or not (rec['fields'] or rec['confirmed']): continue
        for c,v in rec['fields'].items():
            if c in d.columns: d.at[i,c]=v
        if '試塗次數' in rec['fields']:
            d.at[i,'次數判定方式']='人工確認'; d.at[i,'次數判定依據']='人工確認紀錄（原始紀錄保留）'
        if '最終試塗結果' in rec['fields'] or '生產判定' in rec['fields']: d.at[i,'最終結果判定依據']='人工確認紀錄（原始紀錄保留）'
        d.at[i,'人工確認']=rec['confirmed']; d.at[i,REVIEW_STATUS]='人工已確認' if rec['confirmed'] else '人工已修正'
    return normalize_edits(d)


def review_changes(before,after,keys,records):
    old=before.set_index('事件編號'); new=after.set_index('事件編號'); updates={}; conflicts=[]
    for eid,r in new.iterrows():
        o=old.loc[eid]; changed={c:review_scalar(r[c]) for c in REVIEW_FIELDS if c in r.index and review_scalar(r[c])!=review_scalar(o[c])}
        checked=bool(r.get('人工確認',False)); was=bool(o.get('人工確認',False))
        if not changed and checked==was: continue
        k=keys.get(str(eid))
        if not k: conflicts.append(str(eid)); continue
        rec=records.get(k,{'fields':{},'confirmed':False}); fields=dict(rec['fields']); fields.update(changed)
        # Explicit confirmation freezes even unchanged fields. Ordinary edits freeze only touched fields.
        if checked: fields.update({c:review_scalar(r[c]) for c in REVIEW_FIELDS if c in r.index})
        updates[k]=review_validate({'fields':fields,'confirmed':checked,'updated_at':dt.datetime.now(dt.timezone.utc).isoformat()})
    return updates,conflicts


def review_backup(records,namespace):
    return json.dumps({'schema':REVIEW_SCHEMA,'namespace':namespace,'records':records},ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8')


def review_read_backup(raw,namespace):
    if len(raw)>20_000_000: raise ValueError('備份檔過大')
    obj=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(obj,dict) or obj.get('schema')!=REVIEW_SCHEMA or obj.get('namespace')!=namespace or not isinstance(obj.get('records'),dict): raise ValueError('備份版本或資料庫命名空間不符')
    out={}
    for k,v in obj['records'].items():
        if not re.fullmatch('[0-9a-f]{64}',k): raise ValueError('來源識別碼格式錯誤')
        out[k]=review_validate(v)
    return out


class ReviewRemote:
    # Supabase PostgREST; credentials stay on the server. No raw workbook/remarks are transmitted.
    def __init__(self,url,key,namespace):
        from urllib.parse import urlsplit
        url=url.rstrip('/'); p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.query or p.fragment: raise ValueError('Supabase URL 必須為 HTTPS')
        if not key or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',namespace): raise ValueError('確認資料庫設定不完整')
        self.url=url+'/rest/v1/pvf_manual_reviews'; self.key=key; self.namespace=namespace
    def request(self,method,params,body=None):
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        from urllib.error import HTTPError,URLError
        headers={'apikey':self.key,'Authorization':'Bearer '+self.key,'Accept':'application/json','Content-Type':'application/json'}
        if method=='POST': headers['Prefer']='resolution=merge-duplicates,return=minimal'
        req=Request(self.url+'?'+urlencode(params),data=None if body is None else json.dumps(body,ensure_ascii=False,allow_nan=False).encode('utf-8'),headers=headers,method=method)
        try:
            with urlopen(req,timeout=12) as res: raw=res.read()
        except HTTPError as ex: raise RuntimeError(f'線上資料庫 HTTP {ex.code}') from None
        except (URLError,TimeoutError): raise RuntimeError('線上資料庫連線失敗') from None
        return json.loads(raw) if raw else None
    def load(self,keys):
        keys=sorted(set(keys)); out={}
        for i in range(0,len(keys),25):
            data=self.request('GET',{'select':'fingerprint,payload','namespace':'eq.'+self.namespace,'fingerprint':'in.('+','.join(keys[i:i+25])+')','limit':'25'})
            for r in data or []:
                if r['fingerprint'] in keys: out[r['fingerprint']]=review_validate(r['payload'])
        return out
    def save(self,records):
        # A single upsert request for the current batch; different events are never overwritten.
        if records: self.request('POST',{'on_conflict':'namespace,fingerprint'},[{'namespace':self.namespace,'fingerprint':k,'payload':review_validate(v)} for k,v in records.items()])


_BROWSER_HTML = r"""<!doctype html><html><body><script>
const send=(type,extra={})=>parent.postMessage({isStreamlitMessage:true,type,...extra}, '*');
let last=null;
window.addEventListener('message',e=>{
 if(e.source!==parent || e.data?.type!=='streamlit:render')return;
 const a=e.data.args, id=a.command.id;
 if(last===id)return; last=id;
 try {
   const name='pvf.manual.review.v1.'+a.namespace;
   const read=()=>{const x=JSON.parse(localStorage.getItem(name)||'{"schema":1,"records":{}}'); if(x.schema!==1||!x.records||typeof x.records!=='object'||Array.isArray(x.records))throw Error('Invalid stored record'); return x;};
   // Test storage access even for a new dataset, before allowing edits.
   const probe=name+'.probe'; localStorage.setItem(probe,'1'); if(localStorage.getItem(probe)!=='1')throw Error('Storage unavailable'); localStorage.removeItem(probe);
   let data=read();
   if(a.command.updates){
     for(const [k,v] of Object.entries(a.command.updates)) data.records[k]=v;
     localStorage.setItem(name,JSON.stringify(data));
     data=read();
     for(const [k,v] of Object.entries(a.command.updates))if(JSON.stringify(data.records[k])!==JSON.stringify(v))throw Error('Save verification failed');
   }
   send('streamlit:setComponentValue',{value:{id,ok:true,records:data.records},dataType:'json'});
 } catch(err){send('streamlit:setComponentValue',{value:{id,ok:false,error:String(err.message||err)},dataType:'json'});}
});
send('streamlit:componentReady',{apiVersion:1});send('streamlit:setFrameHeight',{height:0});
</script></body></html>"""


def browser_review_component(namespace,command):
    import tempfile
    from pathlib import Path
    import streamlit.components.v1 as components
    # Inline asset means replacing app.py alone is sufficient.
    path=Path(tempfile.gettempdir())/('pvf_review_component_'+hashlib.sha256(_BROWSER_HTML.encode()).hexdigest()[:16]); path.mkdir(exist_ok=True)
    (path/'index.html').write_text(_BROWSER_HTML,encoding='utf-8')
    component=components.declare_component('pvf_review_browser_v1',path=str(path))
    return component(namespace=namespace,command=command,key='pvf_browser_'+namespace,default=None)


TRIAL_NOTE='逐次分析以事件編號＋試塗序次為唯一鍵；同次可有多項異常，但同層同項僅計一次。底漆 Primer coat 即正面底漆；背面底漆獨立統計，同層同次同項只計一次。異常相關試塗率＝為處理該異常而執行的試塗次數（含NG、OK持續改善、OK調整與最後OK採用）／已知總試塗次數；非實際不良率；無異常紀錄指備註未記載該項異常，並非各塗層皆經獨立驗證合格。試塗次數、結果、異常未確認者另列，未定位異常不計入次數。各階段紀錄完整度不同時，比例僅供描述比較。'


TRIAL_LAYERS={'面漆 Topcoat':('面漆',),'底漆 Primer coat':('底漆',),'背面底漆 Back primer':('背底漆',)}
ANALYSIS_COATS=list(TRIAL_LAYERS)


TRIAL_KEY=['事件編號','試塗序次']



MEASURED_OK_BASIS='業務規則OK：本次有實測，未記載NG或新異常'
SELECTED_OK_BASIS='依採用條件及最終OK推定'
# Require actual numerical readings of all three quality items in the same
# ordinal-specific fragment; a specification or later attempt cannot supply them.
def complete_trial_measurements(fragment):
    t=norm(fragment)
    num=r'[+-]?\d+(?:\.\d+)?'
    e=bool(re.search(r'(?<![A-Z])(?:Δ?E\*?)\s*[:=]\s*'+num,t,re.I))
    film=bool(re.search(r'(?:總)?膜厚\s*[:=]?\s*'+num+r'\s*(?:um|μm|µm)(?![A-Za-z0-9])',t,re.I))
    gloss=bool(re.search(r'光澤\s*[:=]?\s*'+num+r'\s*GU(?![A-Za-z0-9])',t,re.I))
    return e and film and gloss

# Distinguish the trial outcome, purpose of the retry and release decision.
QUALITY_RECHECK=re.compile(r'待確認|需(?:要)?(?:再|重新)?確認|須(?:再|重新)?確認|再確認|重新確認|待判|待核|品質疑慮')
PRODUCTION_HOLD=re.compile(r'退料|暫緩投產|暫緩生產|停止試塗|不(?:同意|可|得)投產|不(?:同意|可|得)生產|換色生產後續訂單')
def trial_source_segments(r):
    evidence=norm(r.get('試塗證據',''))
    fragments=re.split(r'Excel列\d+[:：]',evidence)
    return [t for t in (fragments[1:] if len(fragments)>1 else [evidence]) if t.strip() and '缺逐次來源證據' not in t]

def trial_release_text(t):
    # A routine header "確認色差、膜厚、表面品質" is not approval.
    return bool(RELEASE_CONFIRM.search(t) or re.search(r'同意(?:直接)?(?:生產|投產)|特採(?:生產|投產)|依此條件(?:生產|投產)|直接投產',t))

def infer_measured_trial_ok(base,loc,pending):
    out=base.copy()
    purpose_rules=(IMPROVEMENT_RULE,FINAL_REASON_RULE)
    actual=loc[~loc['層別判定'].isin(purpose_rules)]
    positive=set(actual[TRIAL_KEY].itertuples(index=False,name=None))
    pending_ids=set(pending['事件編號'])
    bad_text=re.compile(r'(?<![A-Z])NG(?![A-Z])|不合格|不符|超規|不足|過高|過低|異常|不佳|不良|不相容',re.I)
    for idx,r in out.iterrows():
        if '矛盾' in str(r.get('結果依據','')) or '衝突' in str(r.get('確認事項','')) or '矛盾' in str(r.get('確認事項','')): continue
        segments=trial_source_segments(r)
        evidence='\n'.join(segments)
        observed=any(measured(t) for t in segments)
        key=(r['事件編號'],r['試塗序次'])
        res=r['試塗結果']
        if res in ('特採','特採待確認'):
            if r['試塗次數']==1 and generic_result(evidence)==('', 'OK') and not QUALITY_RECHECK.search(evidence):
                out.at[idx,'試塗結果']='OK'
                out.at[idx,'結果依據']='單次原文明示OK；條件投產與品質結果分列'
                continue
            out.at[idx,'試塗結果']='NG'
            out.at[idx,'結果依據']='特採／待確認為處置，品質結果列NG'
            continue
        if res!=UNKNOWN: continue
        if not evidence: continue
        if key in positive or bad_text.search(evidence) or QUALITY_RECHECK.search(evidence) or PRODUCTION_HOLD.search(evidence) or trial_release_text(evidence):
            out.at[idx,'試塗結果']='NG'
            out.at[idx,'結果依據']='本次異常／待確認／條件投產紀錄，依業務規則判NG'
        elif observed and r['事件編號'] not in pending_ids:
            out.at[idx,'試塗結果']='OK'
            out.at[idx,'結果依據']=MEASURED_OK_BASIS
    return out

def trial_disposition(r):
    t='\n'.join(trial_source_segments(r))
    action=norm(r.get('本次處置',''))
    selected=pd.to_numeric(r.get('採用試塗次序'),errors='coerce')
    is_selected=pd.notna(selected) and r['試塗序次']==selected
    final=r['試塗序次']==r['試塗次數']
    prod=r.get('生產判定','')
    res=r['試塗結果']
    if PRODUCTION_HOLD.search(t) or (final and prod in ('退料','推定退料','暫緩投產')):
        return '退料／暫緩投產'
    if res=='NG':
        if trial_release_text(t) or (final and (pd.isna(selected) or is_selected) and prod in ('特採投產','可投產')):
            return '同意投產'
        if QUALITY_RECHECK.search(t) or (final and prod in ('特採待確認','待確認')):
            return '待確認'
        return '再試／改善' if FOLLOWUP.search(t) or not final else '未記錄'
    if res=='OK':
        if re.search(r'直接(?:生產|投產)',t) and re.search(r'添加|增加|調整|降低|提高|加厚|減少',t):
            return '調整後投產'
        if is_selected or trial_release_text(t) or (final and prod=='可投產'): return '可投產'
        if '持續改善' in action: return '持續改善'
    return '未記錄'

def trial_quality_analysis(g,ledger,faults,phases,adjustments=None,detail_only=False):
    """One row per known attempt; ordinal-specific documented faults only."""
    ev=g.drop_duplicates('事件編號')
    base=ledger[ledger['事件編號'].isin(ev['事件編號'])].copy().drop_duplicates(TRIAL_KEY)
    extras=[c for c in ['採用試塗次序','生產判定','確認事項','最終結果判定依據'] if c in ev.columns]
    base=base.merge(ev[['事件編號','底漆代碼','試塗次數','首次試塗結果','最終試塗結果',*extras]],on='事件編號',how='left',validate='many_to_one')
    # A one-attempt event with contradictory first/final results needs confirmation.
    # A final event outcome is never automatically a trial outcome.
    conflict=base['試塗次數'].eq(1)&base['首次試塗結果'].isin(['OK','NG'])&base['最終試塗結果'].isin(['OK','NG'])&base['首次試塗結果'].ne(base['最終試塗結果'])
    base.loc[conflict,'試塗結果']=UNKNOWN
    base.loc[conflict,'結果依據']='單次事件首次／最終結果矛盾，待核對'
    base['試塗結果']=base['試塗結果'].where(base['試塗結果'].isin(['OK','NG','特採','特採待確認']),UNKNOWN)
    f=faults[faults['事件編號'].isin(ev['事件編號'])].copy()
    f['試塗序次']=pd.to_numeric(f['試塗序次'],errors='coerce')
    phase_map=ev.set_index('事件編號')['改善階段']
    f['改善階段']=f['事件編號'].map(phase_map)
    f=f.merge(base[TRIAL_KEY].assign(_matched=True),on=TRIAL_KEY,how='left',validate='many_to_one')
    pending=f[f['_matched'].ne(True)].drop(columns='_matched').copy()
    pending['待核原因']=np.where(pending['試塗序次'].isna(),'異常試塗序次未確認','無對應已知試塗次序／超出確認次數')
    loc=f[f['_matched'].eq(True)].drop(columns='_matched').drop_duplicates(TRIAL_KEY+['異常塗層','異常內容'])
    improving=set(loc.loc[loc['層別判定'].eq(IMPROVEMENT_RULE),TRIAL_KEY].itertuples(index=False,name=None))
    improve_mask=pd.Series([k in improving for k in base[TRIAL_KEY].itertuples(index=False,name=None)],index=base.index)&base['試塗結果'].eq(UNKNOWN)
    base.loc[improve_mask,'試塗結果']='OK'
    base.loc[improve_mask,'結果依據']=IMPROVEMENT_BASIS
    base=infer_measured_trial_ok(base,loc,pending)
    released=set(loc.loc[loc['判定依據'].str.contains(FINAL_RELEASE_RULE,regex=False,na=False),TRIAL_KEY].itertuples(index=False,name=None))
    release_mask=pd.Series([k in released for k in base[TRIAL_KEY].itertuples(index=False,name=None)],index=base.index,dtype=bool)
    base.loc[release_mask,'試塗結果']='NG'
    base.loc[release_mask,'結果依據']=FINAL_RELEASE_RULE+'；原文最終OK為放行結果'
    base.loc[base['試塗結果'].isin(['特採','特採待確認']),'試塗結果']='NG'
    # Attach only matched fault records; never copy event-level fault labels to attempts.
    def names(h,include_layer=False):
        inferred=(h['異常角色'].fillna('').str.contains(THICKNESS_INFERENCE_ROLE,regex=False)&h['層別判定'].eq('合理推定')) if '異常角色' in h and '層別判定' in h else pd.Series(False,index=h.index)
        labels=h['異常內容']+pd.Series(np.where(inferred,'（推定）',''),index=h.index)
        labels=labels+pd.Series(np.where(h['異常角色'].fillna('').str.contains('前次異常再試目的',regex=False),'（再試目的）',''),index=h.index)
        if include_layer: labels=h['異常塗層']+'：'+labels
        return '；'.join(dict.fromkeys(labels))
    # Display quality status independently of the numeric defect counts.
    # Positive fault evidence always wins, even for an accepted/OK trial.
    pending_ids=set(pending['事件編號'])
    observed=set(loc[TRIAL_KEY].itertuples(index=False,name=None))
    others=loc[~loc['異常塗層'].isin(('面漆','底漆','背底漆'))]
    unresolved_layers=others[~others['異常塗層'].isin(('製程因素','背面漆'))]
    ambiguous_keys=set(unresolved_layers[TRIAL_KEY].itertuples(index=False,name=None))
    keys=list(base[TRIAL_KEY].itertuples(index=False,name=None))
    results=base['試塗結果'].tolist()
    def missing_label(k,res,other=False):
        if k[0] in pending_ids: return '待核對（異常次序未明）'
        if k in ambiguous_keys and not other and any(x in ('正面（層別未明）','塗層未確認') for x in unresolved_layers.loc[(unresolved_layers['事件編號']==k[0])&(unresolved_layers['試塗序次']==k[1]),'異常塗層']): return '層別待確認'
        if res=='NG' and k not in observed: return '異常項目未確認' if other else '層別待確認'
        if res in (UNKNOWN,'特採','特採待確認'): return '待確認'
        return '無異常紀錄'
    layer_cols={'面漆異常 Topcoat':('面漆',),'底漆異常 Primer':('底漆',),'背面底漆異常':('背底漆',)}
    for col,layers in layer_cols.items():
        h=loc[loc['異常塗層'].isin(layers)]
        group={k:names(v) for k,v in h.groupby(TRIAL_KEY)}
        base[col]=[group.get(k,missing_label(k,res)) for k,res in zip(keys,results)]
    group={k:names(v,True) for k,v in others.groupby(TRIAL_KEY)}
    base['其他／層別未明異常']=[group.get(k,missing_label(k,res,other=True)) for k,res in zip(keys,results)]
    infer=loc[loc['層別判定'].eq('合理推定')] if '層別判定' in loc else loc.iloc[:0]
    infomap={key:names(h,True) for key,h in infer.groupby(TRIAL_KEY)}
    base['層別合理推定']=[infomap.get(k,'') for k in base[TRIAL_KEY].itertuples(index=False,name=None)]
    if adjustments is None:
        adjustments=pd.DataFrame(columns=['事件編號','試塗序次','調整對象','調整內容','原始列號'])
    adj=adjustments[adjustments['事件編號'].isin(ev['事件編號'])].copy()
    adj['試塗序次']=pd.to_numeric(adj['試塗序次'],errors='coerce')
    adj=adj.merge(base[TRIAL_KEY].assign(_matched=True),on=TRIAL_KEY,how='left',validate='many_to_one')
    adj_pending=adj[adj['_matched'].ne(True)].drop(columns='_matched')
    adj_loc=adj[adj['_matched'].eq(True)].drop(columns='_matched')
    for col in ['調整對象','調整內容']:
        amap={key:'；'.join(dict.fromkeys(h[col].astype(str))) for key,h in adj_loc.groupby(TRIAL_KEY)}
        base[col]=[amap.get(k,'未記錄') for k in base[TRIAL_KEY].itertuples(index=False,name=None)]
    # Keep approval/production decisions visible in the concise review, even if no physical adjustment was made.
    if '同段處置紀錄' in loc:
        disposal={k:'；'.join(dict.fromkeys(str(x) for x in h['同段處置紀錄'] if norm(x))) for k,h in loc.groupby(TRIAL_KEY)}
    else: disposal={}
    def combined_action(k,action):
        if action=='未記錄' and disposal.get(k): return disposal[k]
        return action
    base['本次處置']=[combined_action(k,act) for k,act in zip(keys,base['調整內容'])]
    if '採用試塗次序' in base:
        selected=base['試塗序次'].eq(pd.to_numeric(base['採用試塗次序'],errors='coerce'))&base['試塗結果'].eq('OK')
        for idx,r in base.loc[selected].iterrows():
            desc=f'依第{int(r["試塗序次"])}次條件生產'
            old=r['本次處置']
            base.at[idx,'本次處置']=desc if old=='未記錄' else old+'；'+desc
    base['處置判定']=base.apply(trial_disposition,axis=1) if len(base) else pd.Series(dtype=str)
    for idx,r in base[base['本次處置'].eq('未記錄')].iterrows():
        t='\n'.join(trial_source_segments(r))
        if r['處置判定']=='同意投產':
            m=RELEASE_CONFIRM.search(t)
            if m: base.at[idx,'本次處置']=m.group()
        elif r['處置判定']=='待確認':
            m=QUALITY_RECHECK.search(t)
            if m: base.at[idx,'本次處置']=m.group()
    base['異常序次待核']=np.where(base['事件編號'].isin(pending_ids),'同事件有未定位異常（不分配至本次）','')
    final_related=set(loc.loc[loc['層別判定'].eq(FINAL_REASON_RULE),TRIAL_KEY].itertuples(index=False,name=None))
    non_final_related=set(loc.loc[loc['層別判定'].ne(FINAL_REASON_RULE),TRIAL_KEY].itertuples(index=False,name=None))
    def quality_status(k,res):
        if res=='OK' and k in final_related and k not in non_final_related: return 'OK（前次異常處理後採用）'
        if res=='OK' and k in improving: return 'OK（持續改善）'
        if k in observed: return 'OK（有異常紀錄）' if res=='OK' else '有已定位異常'
        if k[0] in pending_ids: return '待核對（異常次序未明）'
        if res=='OK': return 'OK（無異常紀錄）'
        if res=='NG': return 'NG（異常項目未確認）'
        return '待確認'
    base['異常紀錄狀態']=[quality_status(k,res) for k,res in zip(keys,results)]
    # An explicit MEK item OK does not promote the overall trial to OK.
    event_text=ev.set_index('事件編號')[REMARK].to_dict() if REMARK in ev else {}
    def item_status(r):
        context=norm(event_text.get(r['事件編號'],''))
        front=bool(norm(r.get('面漆代碼','')))
        rear=bool(MEK_REAR_RE.search(context) or any(l in ('背底漆','背面漆') for _,_,_,l in material_mentions(context)))
        segments=re.split(r'Excel列\d+[:：]',norm(r.get('試塗證據','')))
        tests=[x for frag in segments for x in mek_item_records(frag,front,rear) if x[0]=='面漆']
        states={x[1] for x in tests}
        return ('／'.join(sorted(states))+'（待核對）' if len(states)>1 else next(iter(states),'未記錄'), '；'.join(dict.fromkeys(x[2] for x in tests)))
    item_rows=[item_status(r) for _,r in base.iterrows()]
    base['面漆MEK結果']=[x[0] for x in item_rows]
    base['面漆MEK紀錄']=[x[1] for x in item_rows]
    base=base.sort_values([DATE,'事件編號','試塗序次']).reset_index(drop=True)
    # Task 1 only processes and validates records; skip all phase statistics.
    if detail_only:
        return {'逐次異常明細':base,'未定位異常':pending,'已定位異常來源':loc,
                '逐次調整明細':adj_loc,'未定位調整':adj_pending,'次數未確認案件':unknown_count_view(ev)}
    summary=[]; counts=[]; detail=[]; code=[]
    valid_codes={'面漆 Topcoat':'面漆代碼','底漆 Primer coat':'底漆代碼'}
    def count_keys(h): return len(h[TRIAL_KEY].drop_duplicates())
    outcome_sets={res:set(base.loc[base['試塗結果'].eq(res),TRIAL_KEY].itertuples(index=False,name=None)) for res in ('OK','NG',UNKNOWN)}
    def stats(h,n):
        keys=set(h[TRIAL_KEY].itertuples(index=False,name=None)); k=len(keys)
        return {'異常相關試塗次數':k,'已知總試塗次數':n,'異常相關試塗率 (%)':100*k/n if n else np.nan,
                '相關NG次數':len(keys&outcome_sets['NG']),'相關未確認次數':len(keys&outcome_sets[UNKNOWN]),'相關OK次數':len(keys&outcome_sets['OK'])}
    for phase in phases:
        b=base[base['改善階段'].eq(phase)]; h=loc[loc['改善階段'].eq(phase)]; e=ev[ev['改善階段'].eq(phase)]
        n=len(b); ok=int(b['試塗結果'].eq('OK').sum()); ng=int(b['試塗結果'].eq('NG').sum()); special=int(b['試塗結果'].isin(['特採','特採待確認']).sum()); improving_count=int(b['異常紀錄狀態'].eq('OK（持續改善）').sum())
        summary.append({'改善階段':phase,'已知總試塗次數':n,'OK次數':ok,'OK無異常紀錄次數':int(b['異常紀錄狀態'].eq('OK（無異常紀錄）').sum()),'OK有異常紀錄次數':int(b['異常紀錄狀態'].eq('OK（有異常紀錄）').sum()),'OK異常處理後採用次數':int(b['異常紀錄狀態'].eq('OK（前次異常處理後採用）').sum()),'OK量測推定次數':int((b['試塗結果'].eq('OK')&b['結果依據'].eq(MEASURED_OK_BASIS)).sum()),'OK採用條件次數':int((b['試塗結果'].eq('OK')&b['結果依據'].eq(SELECTED_OK_BASIS)).sum()),'NG次數':ng,'OK持續改善次數':improving_count,'NG同意投產次數':int((b['試塗結果'].eq('NG')&b['處置判定'].eq('同意投產')).sum()),'結果未確認次數':n-ok-ng,'異常相關試塗次數':count_keys(h),'無定位異常紀錄次數':n-count_keys(h),'試塗次數未確認案件':int(e['試塗次數'].isna().sum()),'未定位異常紀錄數':int(pending['改善階段'].eq(phase).sum())})
        for label,layers in TRIAL_LAYERS.items():
            all_layer=loc[loc['異常塗層'].isin(layers)]
            q=h[h['異常塗層'].isin(layers)]
            counts.append({'塗層':label,'改善階段':phase,**stats(q,n)})
            for defect in sorted(all_layer['異常內容'].unique()):
                detail.append({'塗層':label,'異常項目':defect,'改善階段':phase,**stats(q[q['異常內容'].eq(defect)],n)})
            if label not in valid_codes: continue
            field=valid_codes[label]; values=base[field].map(norm)
            for c in sorted(values[values.map(lambda v: bool(v and ' / ' not in v and valid_material_code(v)))].unique()):
                sub=b[b[field].map(norm).eq(c)]
                subkeys=sub[TRIAL_KEY]
                ff=q.merge(subkeys,on=TRIAL_KEY,how='inner')
                cf=all_layer.merge(base.loc[values.eq(c),TRIAL_KEY],on=TRIAL_KEY,how='inner')
                for defect in ['全部異常']+sorted(cf['異常內容'].unique()):
                    hh=ff if defect=='全部異常' else ff[ff['異常內容'].eq(defect)]
                    code.append({'塗層':label,'塗料代碼':c,'異常項目':defect,'改善階段':phase,**stats(hh,len(sub))})
    statcols=['異常相關試塗次數','已知總試塗次數','異常相關試塗率 (%)','相關NG次數','相關未確認次數','相關OK次數']
    counts=pd.DataFrame(counts,columns=['塗層','改善階段',*statcols])
    detail=pd.DataFrame(detail,columns=['塗層','異常項目','改善階段',*statcols])
    code=pd.DataFrame(code,columns=['塗層','塗料代碼','異常項目','改善階段',*statcols])
    def wide(frame,keys):
        out=[]
        for k,h in frame.groupby(keys,sort=False):
            if not isinstance(k,tuple): k=(k,)
            row=dict(zip(keys,k)); h=h.set_index('改善階段')
            for phase in phases:
                a=h.loc[phase]; v=a['異常相關試塗率 (%)']; n=int(a['已知總試塗次數']); hits=int(a['異常相關試塗次數'])
                row[phase]=f'{hits}/{n}次 ({v:.2f}%)' if n else '—'
            pre=h.loc[phases[0],'異常相關試塗率 (%)']; post=h.loc[phases[-1],'異常相關試塗率 (%)']
            row['差值 (百分點)']=post-pre; row['相對下降 (%)']=(pre-post)/pre*100 if pd.notna(pre) and pd.notna(post) and pre>0 else np.nan
            out.append(row)
        return pd.DataFrame(out,columns=[*keys,*phases,'差值 (百分點)','相對下降 (%)'])
    return {'逐次異常明細':base,'各階段試塗總覽':pd.DataFrame(summary),'塗層逐次比較':wide(counts,['塗層']),'異常逐次比較':wide(detail,['塗層','異常項目']),'色號逐次比較':wide(code,['塗層','塗料代碼','異常項目']),'塗層逐次原始統計':counts,'異常逐次原始統計':detail,'色號逐次原始統計':code,'未定位異常':pending,'已定位異常來源':loc,'逐次調整明細':adj_loc,'未定位調整':adj_pending,'次數未確認案件':unknown_count_view(ev)}



def compact_trial_view(base):
    # Operational review: keep essential identification and quality fields together.
    # Full audit retains event IDs, separate front/back primer, MEK raw readings and decisions.
    cols=['改善階段',DATE,'訂單號碼','試塗序次','試塗結果','面漆代碼','本次面漆批號','面漆異常 Topcoat','底漆異常 Primer','背面底漆異常','其他／層別未明異常','處置判定','本次處置']
    out=base[cols].copy()
    # A batch/coat issue that cannot yet be located stays visible rather than silently disappearing.
    if '異常序次待核' in base:
        pending=base['異常序次待核'].fillna('').ne('')
        out.loc[pending,'其他／層別未明異常']=(out.loc[pending,'其他／層別未明異常'].astype(str)+'；'+base.loc[pending,'異常序次待核'].astype(str))
    return out.rename(columns={'面漆異常 Topcoat':'面漆處理項目 Topcoat','底漆異常 Primer':'底漆處理項目 Primer','背面底漆異常':'背面底漆處理項目 Back primer','其他／層別未明異常':'其他／層別未明項目'})


TASK1_METHODS=pd.DataFrame([
 ('逐次分析',TRIAL_NOTE),
 ('PVF篩選','僅43CP，依PVF關鍵字、PNB代碼、批號與關聯紀錄辨識；TSBGPC8NQ排除。'),
 ('異常歸屬','按原始備註逐次擷取；面漆、正面底漆、背面底漆及其他層別分開；未定位保留原文。'),
 ('正面膜厚異常分層','同次明示正面或未指明層別的膜厚不足／過高，且有雙層名目及同一量測列總膜厚、底漆實測，先計算面漆＝總膜厚－底漆；各層於所有同次配對值偏離名目至少20%且方向符合記錄，分別列為推定異常。可同時歸屬兩層；若均未達20%，以同一方向絕對膜厚偏差貢獻達70%的主要層合理推定；不能獨立證明超規，明示層別優先，不由正常量測新增NG，不跨試次取值。'),
 ('底漆膜厚不足推定','明示膜厚不足且本次底漆實測比正面雙層名目規格的底漆值低至少20%，才合理推定底漆膜厚不足；20%是暫定辨識門檻，非品質規格下限。未記錄膜厚不足或明確調整方向時，不從數值新增異常；明示層別優先，資料不足不分配。'),
 ('表面異常與調整對象','明示層別優先；有面漆試塗證據且無背面歧義時，未明示層別的表面／色差／光澤異常合理推定為面漆；符合連續試塗底漆業務規則者優先歸底漆。調整對象及內容獨立列示，不視為根因；前後層別不明另列。'),
 ('連續試塗底漆表面異常','使用者確認規則：同訂單、同面漆與明示同批號（混批組合一致亦可）、連續兩次NG且兩次面漆MEK OK；前次底漆加溶劑後再試、後次未指定層別之表面樣態不佳，無明示其他層別或其他矛盾異常時，兩次均列底漆表面樣態不佳，不另加面漆表面異常。前次回溯分類並非原文直接記載，證據與業務規則保留於已定位異常來源，納入逐次紀錄率。'),
 ('連續試塗異常延續','全資料適用：同訂單、同面漆、明示同批號且連續兩次NG，前次僅有單一已定位異常並指示再試；後次未記錄新異常，且明示同樣問題未改善，或具有針對相同品質項目的目視／保留板比對與生產條件確認，則延續前次異常之塗層及項目。已明示OK、新異常、不同批號、不同PASS、未定位異常與多重原因不沿用。依據另列且不宣稱獨立驗證。'),
 ('OK調整後直接投產','整次試塗OK，原文指示增加／降低具名面漆或底漆膜厚並直接投產，且本次實測偏離名目方向支持調整時，依使用者確認業務規則登錄該層膜厚不足／過高；此明確方向不需額外20%門檻，僅為操作改善項目而非官方超規。保留OK，納入塗層異常相關試塗率，不計NG，不將一般OK量測或無方向調整判為異常。'),
 ('試塗改善過程','前次單一已定位NG異常，後續同訂單／面漆／批號連續實測，不必等待最終結果才保留改善目的；中間試次未記載新異常或NG，結果列OK、處置列持續改善，保留前次處理項目；納入塗層異常相關試塗率及OK，不計NG。未採用不等於NG；原文與延續依據另存。若有多項異常、不同批號、缺乏連續實測或明示項目OK則不沿用。'),
 ('改善後OK試塗原因','同訂單、面漆、明示同批號的連續試塗，前次NG或OK持續改善已有具體異常，最後實際試塗OK並採用時，延續記錄前次異常為本次試塗原因，納入異常相關試塗率但不計NG，也不視為當次仍存在缺陷；有新異常、跨批號、未定位異常等情況不盲目沿用。'),
 ('連續膜厚處理','同訂單同批號連續實測：前次已定位單層或雙層膜厚異常，後次仍有同方向或未指明方向的正面膜厚異常但層別未明時，延續已確認處理層；不同方向、新明示層別或新問題不強制沿用。後續OK也保留處理項目，不表示該層仍NG。原文及判定依據保留。'),
 ('逐次結果與處置','有實測且未記載NG、新異常、待確認或條件投產時，依業務規則列OK；明示NG、待確認或未明示OK的同意投產列NG。明示OK仍為OK。處置獨立列示；證據不足仍待確認。'),
 ('異常紀錄狀態','明示或合理推定OK且無已定位／未定位異常，列OK（無異常紀錄）；NG無原因列NG（異常項目未確認），不分配塗層；未知／特採待確認及未定位異常分開；已記錄異常優先保留。量測數值不自行判定超規。此狀態僅供稽核，不列入異常次數。'),
 ('MEK逐次判定','MEK試驗結果獨立於整次OK/NG；面漆MEK見底漆屬被測面漆異常，MEK300下OK僅代表MEK達成，不將整次NG改為OK。未明示背面或底漆試驗且具面漆範圍才推定；不跨次沿用MEK測試結果。'),
 ('MEK與膜厚合理推定','同次整體NG、面漆MEK見底漆、調整膜厚及成對總膜厚/底漆量測支持面漆短少時，另列面漆膜厚不足（推定）；同次整體NG、面漆MEK OK、底漆加溶劑且底漆明顯厚於名目時，另列底漆膜厚過高（推定）。所有同次配對讀值與名目差至少20%為暫定辨識條件，非規格或確定根因。推定異常納入紀錄率但個別標記，同一塗層同次僅計一次。'),
 ('改善幅度','(前期相關試塗率－末期相關試塗率)÷前期相關試塗率×100%；前期為零或無分母不計。'),
 ('異常率限制','所有塗層使用同期間同訂單類型已知總試塗次數為分母；非塗層實際不良率，紀錄完整度及色號組成可能影響。')
],columns=['項目','說明'])


def task3_reason_table(raw,phases):
    cols=['異常項目']+[p+'｜'+c for p in phases for c in ['次數','比例 (%)']]+['差值 (百分點)','改善幅度 (%)']
    rows=[]
    for cat,h in raw.groupby('異常項目',sort=False):
        row={'異常項目':cat}; ix=h.set_index('改善階段')
        for phase in phases:
            r=ix.loc[phase]; n=int(r['已知總試塗次數'])
            row[phase+'｜次數']=int(r['異常相關試塗次數']) if n else np.nan
            row[phase+'｜比例 (%)']=r['異常相關試塗率 (%)']
        a=ix.loc[phases[0],'異常相關試塗率 (%)']; b=ix.loc[phases[-1],'異常相關試塗率 (%)']
        row['差值 (百分點)']=b-a
        row['改善幅度 (%)']=(a-b)/a*100 if pd.notna(a) and pd.notna(b) and a>0 else np.nan
        rows.append(row)
    out=pd.DataFrame(rows,columns=cols)
    if len(out):
        out=out.sort_values([phases[-1]+'｜次數',phases[0]+'｜次數','異常項目'],ascending=[False,False,True],na_position='last')
    return out.round(2)


def task3_layer_charts(raw,phases,label):
    import plotly.graph_objects as go
    out={}; colors=['#64748b','#27876c'] if len(phases)==2 else PHASE_COLORS
    cats=raw.groupby('異常項目')['異常相關試塗次數'].sum().sort_values(ascending=False).index.tolist()
    for i in range(0,len(cats),6):
        group=cats[i:i+6]; fig=go.Figure()
        for phase,color in zip(phases,colors):
            q=raw[raw['改善階段'].eq(phase)].set_index('異常項目').reindex(group)
            y=q['異常相關試塗率 (%)']
            if not y.notna().any(): continue
            labels=[f'{int(k)}/{int(n)}次 · {v:.2f}%' if pd.notna(v) else '' for v,k,n in zip(y,q['異常相關試塗次數'],q['已知總試塗次數'])]
            fig.add_bar(x=y,y=group,orientation='h',name=phase,marker_color=color,text=labels,textposition=['inside' if pd.notna(v) and v>=65 else 'outside' for v in y],insidetextfont={'color':'white'},outsidetextfont={'color':'#203344'},cliponaxis=False,hovertemplate='%{y}<br>%{text}<extra>%{fullData.name}</extra>')
        if not fig.data: continue
        title=label+'｜各異常相關試塗率改善前後'+(f' ({i//6+1})' if len(cats)>6 else '')
        fig.update_layout(title=title,barmode='group',template='plotly_white',height=max(350,90*len(group)+120),bargap=.25,bargroupgap=.12,margin=dict(l=25,r=105,t=105,b=65),font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=14),legend=dict(orientation='h',y=1.03,x=0,yanchor='bottom'),uniformtext=dict(minsize=10,mode='hide'))
        fig.update_xaxes(title='逐次異常相關試塗率 (%)',range=[0,100],ticksuffix='%',automargin=True)
        fig.update_yaxes(categoryorder='array',categoryarray=group[::-1],automargin=True)
        out[title]=fig
    return out


# Task 2/3 use the SAME standardized trial/issue fact tables as Task 1.
MAIN_COATS=['面漆 Topcoat','底漆 Primer coat']
EFF_NOTE='關聯試塗包含為該層處理而執行的NG及OK試塗；雙層同次可分別計入，不可相加當作整體試塗次數。每次關聯平均停機＝具該層關聯試塗且停機及完整試塗次數均有效之案件的停機分鐘合計 ÷ 該等案件全部實際試塗次數（min/次）。非逐次實測或塗層獨占時間；兩層關聯範圍可能重疊，不可相加。'
QUALITY_NOTE='相關NG、相關OK是整次試塗結果，並非各層獨立NG或OK檢驗結果。異常相關試塗率分母為同階段全部已知試塗次數；同層同次同問題去重。首次相關NG率分母為首次結果已知的試塗案件。多項問題可同次發生，分類次數不可相加當作試塗總數。'

MONTHLY_SCOPE_ALL='全部實際試塗'
MONTHLY_NOTE='每月柱狀值＝該月已知實際試塗序次筆數，單位為次，不除以訂單或事件數。虛線＝該階段每個有已知試塗紀錄月份的平均次數；N為該階段試塗次數合計，不是案件數。同月跨改善階段分開顯示；無已知試塗月份不估算。面漆與底漆同次可能重疊，不可直接相加。'

def monthly_trial_counts(tq,phases):
    """Count actual known trial rows, not jobs. Each layer gets at most one
    related count per physical trial, regardless of number of issue categories."""
    cols=['範圍','改善階段','月份','試塗次數']
    b=tq['逐次異常明細'].drop_duplicates(TRIAL_KEY).copy()
    b=b[b['改善階段'].isin(phases)&b[DATE].notna()].copy()
    if b.empty: return pd.DataFrame(columns=cols)
    b['月份']=pd.to_datetime(b[DATE]).dt.to_period('M').astype(str)
    f=tq['已定位異常來源']
    groups=b.groupby(['改善階段','月份'],sort=False).size().rename('試塗次數').reset_index()
    out=[groups.assign(範圍=MONTHLY_SCOPE_ALL)]
    for label in ANALYSIS_COATS:
        keys=f[f['異常塗層'].isin(TRIAL_LAYERS[label])][TRIAL_KEY].drop_duplicates()
        hit=b.merge(keys,on=TRIAL_KEY,how='inner',validate='one_to_one')
        h=hit.groupby(['改善階段','月份'],sort=False).size().rename('試塗次數').reset_index()
        # Keep zero related trials in months with actual trial records, but do
        # not invent a zero for months with no known trial data.
        h=groups[['改善階段','月份']].merge(h,on=['改善階段','月份'],how='left',validate='one_to_one')
        h['試塗次數']=h['試塗次數'].fillna(0).astype(int)
        out.append(h.assign(範圍=label))
    result=pd.concat(out,ignore_index=True)[cols]
    rank={p:i for i,p in enumerate(phases)}
    result['_rank']=result['改善階段'].map(rank)
    return result.sort_values(['範圍','月份','_rank'],kind='stable').drop(columns='_rank').reset_index(drop=True)

def monthly_trial_summary(monthly,phases):
    rows=[]
    for scope in [MONTHLY_SCOPE_ALL,*ANALYSIS_COATS]:
        for phase in phases:
            h=monthly[monthly['範圍'].eq(scope)&monthly['改善階段'].eq(phase)]
            count=int(h['試塗次數'].sum())
            rows.append({'範圍':scope,'改善階段':phase,'有效紀錄月份數':len(h),'實際試塗次數合計 (N)':count,
                         '每月平均試塗次數':count/len(h) if len(h) else np.nan})
    return pd.DataFrame(rows)

def monthly_trial_fig(go,monthly,phases,scope,order_type):
    data=monthly[monthly['範圍'].eq(scope)].copy()
    if data.empty: return None
    rank={p:i for i,p in enumerate(phases)}
    data['_rank']=data['改善階段'].map(rank)
    data=data.sort_values(['月份','_rank'],kind='stable').reset_index(drop=True)
    data['x']=np.arange(len(data))
    colors=['#64748b','#d79b3e'] if len(phases)==2 else ['#64748b','#3087a8','#d79b3e']
    fig=go.Figure(); subtitles=[]
    for phase,color in zip(phases,colors):
        h=data[data['改善階段'].eq(phase)]
        if h.empty:
            subtitles.append(f'{phase}：無已知紀錄')
            continue
        values=h['試塗次數'].astype(int)
        total=int(values.sum()); avg=float(values.mean())
        subtitles.append(f'{phase} 月均 {avg:.2f} 次（N={total}次）')
        fig.add_bar(x=h['x'],y=values,name=phase,marker_color=color,width=.68,
                    text=values.astype(str),textposition='outside',cliponaxis=False,
                    customdata=h[['月份','改善階段']].to_numpy(),
                    hovertemplate='%{customdata[0]}｜%{customdata[1]}<br>實際試塗：%{y:.0f} 次<extra></extra>')
        # Numeric x positions avoid ambiguity when one calendar month is split across phases.
        fig.add_shape(type='line',x0=float(h['x'].min())-.43,x1=float(h['x'].max())+.43,y0=avg,y1=avg,
                      line=dict(color=color,dash='dash',width=1.5),layer='above')
    labels=[v[2:].replace('-','/') for v in data['月份']]
    for i,row in data.iterrows():
        if data['月份'].eq(row['月份']).sum()>1: labels[i]+= '｜'+row['改善階段']
    ymax=max(1,int(data['試塗次數'].max()))
    fig.update_layout(title=dict(text=f'{order_type}｜{scope}｜月別試塗次數<br><sup>'+ '　｜　'.join(subtitles)+'</sup>',x=.5,xanchor='center'),
                      template='plotly_white',height=470,barmode='overlay',showlegend=False,
                      margin=dict(t=100,b=105,l=55,r=28),font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=13))
    fig.update_xaxes(tickmode='array',tickvals=data['x'].tolist(),ticktext=labels,tickangle=-45,
                     range=[-.6,len(data)-.4],title='有已知試塗紀錄月份（非等時間距）',automargin=True)
    fig.update_yaxes(title='次',range=[0,max(2,ymax*1.25)],dtick=max(1,int(np.ceil(ymax/10))),rangemode='tozero')
    return fig

DOWNTIME_TOTAL='月別總停機時間 (min)'
DOWNTIME_PER_TRIAL='每次試塗平均停機時間 (min/次)'
MONTHLY_DOWNTIME_NOTE='總停機：依案件生產日期歸入月份，彙總有效整筆停機分鐘，每案件在同一範圍只計一次。面漆／底漆為有該層相關試塗的案件整筆停機，非各塗層獨占時間；雙層可能重疊，不可相加。部分時間缺漏僅彙總已知值；全部缺漏不以0代替。有已知試塗且無該層已定位相關案件時，該層關聯總停機顯示0。總停機平均線為有效月份月均；每次平均＝同時具有效停機及完整已知試塗次數的案件總停機÷該等案件全部實際試塗次數，停機平均線為階段加權平均；非逐次實測或塗層獨占時間。'

def matched_downtime_rows(e,b):
    """One stop record per source group. Pair only complete actual trial counts;
    aggregate duration cannot be split by coat or by individual attempt."""
    e=e.drop_duplicates('事件編號').copy()
    e['_minutes']=pd.to_numeric(e[MIN],errors='coerce')
    e.loc[~np.isfinite(e['_minutes'])|e['_minutes'].lt(0),'_minutes']=np.nan
    count=b.drop_duplicates(TRIAL_KEY).groupby('事件編號').size()
    e['_known_trials']=e['事件編號'].map(count).fillna(0).astype(int)
    declared=pd.to_numeric(e['試塗次數'],errors='coerce')
    e['_pair_complete']=declared.gt(0)&declared.eq(e['_known_trials'])
    return e

def paired_stop_totals(e):
    timed=e[e['_minutes'].notna()]
    paired=timed[timed['_pair_complete']]
    n=int(paired['_known_trials'].sum())
    mins=float(paired['_minutes'].sum()) if n else np.nan
    return timed,paired,n,mins,mins/n if n else np.nan

def monthly_downtime(g,tq,phases):
    """Use event-level recorded downtime exactly once per selected scope.
    Preserve missing values and keep per-trial denominator paired with its
    valid-time numerator. Do not allocate event time to individual coats."""
    cols=['範圍','改善階段','月份','相關案件數','停機有效案件數','停機缺漏案件數',
          '月別總停機時間 (min)','可配對停機分鐘','可配對實際試塗次數','每次試塗平均停機時間 (min/次)']
    e=g.drop_duplicates('事件編號').copy()
    e=e[e['改善階段'].isin(phases)&e[DATE].notna()].copy()
    if e.empty: return pd.DataFrame(columns=cols)
    e['月份']=pd.to_datetime(e[DATE]).dt.to_period('M').astype(str)
    b=tq['逐次異常明細'].drop_duplicates(TRIAL_KEY)
    b=b[b['事件編號'].isin(e['事件編號'])]
    e=matched_downtime_rows(e,b)
    f=tq['已定位異常來源']
    ids={label:set(f[f['異常塗層'].isin(TRIAL_LAYERS[label])]['事件編號']) for label in ANALYSIS_COATS}
    rows=[]
    for (phase,month),em in e.groupby(['改善階段','月份'],sort=False):
        for scope in [MONTHLY_SCOPE_ALL,*ANALYSIS_COATS]:
            h=em if scope==MONTHLY_SCOPE_ALL else em[em['事件編號'].isin(ids[scope])]
            timed,paired,known_trials,paired_time,avg=paired_stop_totals(h)
            total=float(timed['_minutes'].sum()) if len(timed) else (0. if h.empty and em['_known_trials'].sum()>0 else np.nan)
            rows.append({'範圍':scope,'改善階段':phase,'月份':month,'相關案件數':len(h),
                         '停機有效案件數':len(timed),'停機缺漏案件數':len(h)-len(timed),
                         DOWNTIME_TOTAL:total,'可配對停機分鐘':paired_time,'可配對實際試塗次數':known_trials,
                         DOWNTIME_PER_TRIAL:avg})
    return pd.DataFrame(rows,columns=cols).sort_values(['範圍','月份','改善階段'],kind='stable').reset_index(drop=True)

def monthly_downtime_summary(monthly,phases):
    rows=[]
    for scope in [MONTHLY_SCOPE_ALL,*ANALYSIS_COATS]:
        for phase in phases:
            h=monthly[monthly['範圍'].eq(scope)&monthly['改善階段'].eq(phase)]
            valid=h[DOWNTIME_TOTAL].dropna()
            total=float(valid.sum()) if len(valid) else np.nan
            n=int(h['可配對實際試塗次數'].sum())
            paired=float(h['可配對停機分鐘'].sum()) if n else np.nan
            rows.append({'範圍':scope,'改善階段':phase,'有效停機月份數':len(valid),
                         '停機分鐘合計':total,'月均停機分鐘':total/len(valid) if len(valid) else np.nan,
                         '可配對停機分鐘':paired,'可配對實際試塗次數':n,
                         '每次試塗加權平均停機 (min/次)':paired/n if n else np.nan})
    return pd.DataFrame(rows)

def monthly_downtime_fig(go,monthly,phases,scope,order_type,metric=DOWNTIME_TOTAL):
    data=monthly[monthly['範圍'].eq(scope)].copy()
    if data.empty or not data[metric].notna().any(): return None
    rank={p:i for i,p in enumerate(phases)}
    data['_rank']=data['改善階段'].map(rank)
    data=data.sort_values(['月份','_rank'],kind='stable').reset_index(drop=True)
    data['x']=np.arange(len(data))
    colors=['#64748b','#d79b3e'] if len(phases)==2 else ['#64748b','#3087a8','#d79b3e']
    per_trial=metric==DOWNTIME_PER_TRIAL
    fig=go.Figure(); subtitles=[]
    for phase,color in zip(phases,colors):
        h=data[data['改善階段'].eq(phase)]
        valid=h[h[metric].notna()]
        if valid.empty:
            subtitles.append(f'{phase}：無有效停機紀錄')
            continue
        values=valid[metric]
        if per_trial:
            total_minutes=float(valid['可配對停機分鐘'].sum())
            n=int(valid['可配對實際試塗次數'].sum())
            avg=total_minutes/n
            subtitles.append(f'{phase} 加權平均 {avg:.2f} min/次（N={n}次）')
        else:
            total_minutes=float(values.sum()); avg=float(values.mean())
            subtitles.append(f'{phase} 月均 {avg:.2f} min（合計 {total_minutes:.0f} min）')
        unit='min/次' if per_trial else 'min'
        fig.add_bar(x=valid['x'],y=values,name=phase,marker_color=color,width=.68,
                    text=[f'{v:.2f}' if per_trial else f'{v:.0f}' for v in values],textposition='outside',cliponaxis=False,
                    customdata=valid[['月份','改善階段','停機有效案件數','停機缺漏案件數','可配對實際試塗次數']].to_numpy(),
                    hovertemplate='%{customdata[0]}｜%{customdata[1]}<br>停機：'+('%{y:.2f}' if per_trial else '%{y:.0f}')+' '+unit+
                    '<br>有效停機案件：%{customdata[2]}<br>停機缺漏案件：%{customdata[3]}<br>可配對試塗次數：%{customdata[4]}<extra></extra>')
        fig.add_shape(type='line',x0=float(h['x'].min())-.43,x1=float(h['x'].max())+.43,
                      y0=avg,y1=avg,line=dict(color=color,dash='dash',width=1.5),layer='above')
    labels=[v[2:].replace('-','/') for v in data['月份']]
    for i,row in data.iterrows():
        if data['月份'].eq(row['月份']).sum()>1: labels[i]+='｜'+row['改善階段']
    ymax=max(1.,float(data[metric].max()))
    title='月別每次試塗平均停機時間（估算）' if per_trial else '月別總停機時間'
    if scope!=MONTHLY_SCOPE_ALL and not per_trial: title='月別關聯總停機時間'
    fig.update_layout(title=dict(text=f'{order_type}｜{scope}｜{title}<br><sup>'+ '　｜　'.join(subtitles)+'</sup>',x=.5,xanchor='center'),
                      template='plotly_white',height=470,barmode='overlay',showlegend=False,
                      margin=dict(t=100,b=105,l=65,r=28),font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=13))
    fig.update_xaxes(tickmode='array',tickvals=data['x'].tolist(),ticktext=labels,tickangle=-45,
                     range=[-.6,len(data)-.4],title='紀錄月份（非等時間距；缺漏不補0）',automargin=True)
    fig.update_yaxes(title='min/次' if per_trial else 'min',range=[0,max(2,ymax*1.25)],rangemode='tozero',tickformat='.2f' if per_trial else '.0f')
    return fig

def monthly_combined_data(counts,downtime,phases):
    """Align strictly on scope, phase, and calendar month. Time-only months
    retain unknown trial counts; missing downtime is never filled with zero."""
    keys=['範圍','改善階段','月份']
    out=counts.merge(downtime,on=keys,how='outer',validate='one_to_one')
    out['_rank']=out['改善階段'].map({p:i for i,p in enumerate(phases)})
    return out.sort_values(['範圍','月份','_rank'],kind='stable').drop(columns='_rank').reset_index(drop=True)

def monthly_combined_fig(go,combined,phases,scope,order_type,metric=DOWNTIME_TOTAL,show_time_avg=False):
    """Paired columns with explicit offsets; independent axes, fixed metric
    colors and phase background bands. Missing values leave an empty slot."""
    data=combined[combined['範圍'].eq(scope)&combined['改善階段'].isin(phases)].copy()
    if data.empty or not (data['試塗次數'].notna().any() or data[metric].notna().any()): return None
    data['_rank']=data['改善階段'].map({p:i for i,p in enumerate(phases)})
    data=data.sort_values(['月份','_rank'],kind='stable').reset_index(drop=True)
    data['x']=np.arange(len(data),dtype=float)
    count_color='#397fbe'; time_color='#d89537'
    phase_fills=['rgba(100,116,139,0.075)','rgba(216,149,55,0.075)'] if len(phases)==2 else [
        'rgba(100,116,139,0.075)','rgba(48,135,168,0.075)','rgba(216,149,55,0.075)']
    phase_text=['#64748b','#a8732b'] if len(phases)==2 else ['#64748b','#3087a8','#a8732b']
    per_trial=metric==DOWNTIME_PER_TRIAL
    unit='min/次' if per_trial else 'min'
    time_name='平均停機（估算）' if per_trial else ('總停機時間' if scope==MONTHLY_SCOPE_ALL else '關聯總停機時間')
    count_name='試塗次數' if scope==MONTHLY_SCOPE_ALL else '相關試塗次數'
    count_max=max(2.,float(data['試塗次數'].max())*1.36) if data['試塗次數'].notna().any() else 2.
    time_max=max(2.,float(data[metric].max())*1.36) if data[metric].notna().any() else 2.
    fig=go.Figure()
    # Numeric, explicitly shifted x coordinates are reliable with independent
    # overlaid y axes, unlike automatic cross-axis bar grouping.
    shift=.20; width=.34
    for phase,fill,color in zip(phases,phase_fills,phase_text):
        h=data[data['改善階段'].eq(phase)]
        if h.empty: continue
        left=float(h['x'].min())-.50; right=float(h['x'].max())+.50
        fig.add_shape(type='rect',xref='x',yref='paper',x0=left,x1=right,y0=0,y1=1,
                      fillcolor=fill,line=dict(width=0),layer='below')
        fig.add_annotation(x=(left+right)/2,y=.995,xref='x',yref='paper',text=phase,
                           showarrow=False,yanchor='top',font=dict(color=color,size=11))
        known=h[h['試塗次數'].notna()]
        if not known.empty:
            avg=float(known['試塗次數'].mean())
            fig.add_shape(type='line',xref='x',yref='y',x0=left+.06,x1=right-.06,
                          y0=avg,y1=avg,line=dict(color=count_color,dash='dash',width=1.2),layer='below')
        valid=h[h[metric].notna()]
        if show_time_avg and not valid.empty:
            if per_trial:
                denom=int(valid['可配對實際試塗次數'].sum())
                avg=float(valid['可配對停機分鐘'].sum())/denom if denom else np.nan
            else: avg=float(valid[metric].mean())
            if pd.notna(avg):
                fig.add_shape(type='line',xref='x',yref='y2',x0=left+.06,x1=right-.06,
                              y0=avg,y1=avg,line=dict(color=time_color,dash='dot',width=1.2),layer='below')
    known=data[data['試塗次數'].notna()]
    if not known.empty:
        values=known['試塗次數'].astype(int)
        fig.add_bar(x=known['x']-shift,y=values,yaxis='y',name=count_name,
                    marker_color=count_color,width=width,text=values.astype(str),
                    textposition='outside',textfont=dict(size=11,color=count_color),cliponaxis=False,
                    customdata=known[['月份','改善階段']].to_numpy(),
                    hovertemplate='%{customdata[0]}｜%{customdata[1]}<br>'+count_name+'：%{y:.0f} 次<extra></extra>')
    valid=data[data[metric].notna()]
    if not valid.empty:
        fig.add_bar(x=valid['x']+shift,y=valid[metric],yaxis='y2',name=time_name,
                    marker_color=time_color,width=width,
                    customdata=valid[['月份','改善階段','停機有效案件數','停機缺漏案件數','可配對實際試塗次數']].to_numpy(),
                    hovertemplate='%{customdata[0]}｜%{customdata[1]}<br>'+time_name+'：'+('%{y:.2f}' if per_trial else '%{y:.0f}')+' '+unit+
                    '<br>已知停機紀錄：%{customdata[2]}<br>缺漏停機紀錄：%{customdata[3]}<br>可配對試塗：%{customdata[4]}次<extra></extra>')
        # Explicit labels prevent adjacent columns with similar normalized
        # heights from having labels at exactly the same position.
        for _,r in valid.iterrows():
            y=float(r[metric]); ratio=y/time_max
            c=r['試塗次數']; count_ratio=float(c)/count_max if pd.notna(c) else -1.
            dense=len(data)>18
            close=abs(ratio-count_ratio)<.10
            yshift=26 if close else 12
            if dense: yshift+=5
            fig.add_annotation(x=float(r['x'])+shift,y=y,xref='x',yref='y2',text=f'{y:.2f}' if per_trial else f'{y:.0f}',showarrow=False,
                               yshift=yshift,textangle=-40 if dense else 0,font=dict(color='#a56d22',size=10 if dense else 11))
    labels=[v[2:].replace('-','/') for v in data['月份']]
    for i,row in data.iterrows():
        if data['月份'].eq(row['月份']).sum()>1: labels[i]+='｜'+row['改善階段']
    fig.update_layout(title=dict(text=f'{order_type}｜{scope}｜月別試塗次數與停機時間',x=.5,xanchor='center',y=.98,yanchor='top',font=dict(size=18)),
                      template='plotly_white',height=550 if len(data)>18 else 510,barmode='overlay',
                      margin=dict(t=100,b=105,l=65,r=75),
                      font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=13),
                      legend=dict(orientation='h',x=.5,xanchor='center',y=1.015,yanchor='bottom',font=dict(size=12)),
                      yaxis=dict(title=dict(text='試塗次數（次）',font=dict(color=count_color)),range=[0,count_max],
                                 dtick=max(1,int(np.ceil(count_max/10))),showgrid=True,gridcolor='#e8ebef',automargin=True,
                                 tickfont=dict(color=count_color)),
                      yaxis2=dict(title=dict(text=time_name+'（'+unit+'）',font=dict(color=time_color)),overlaying='y',side='right',range=[0,time_max],
                                  showgrid=False,zeroline=False,automargin=True,tickformat='.2f' if per_trial else '.0f',tickfont=dict(color=time_color)))
    fig.update_xaxes(tickmode='array',tickvals=data['x'].tolist(),ticktext=labels,tickangle=-45,
                     range=[-.6,len(data)-.4],title='紀錄月份（非等時間距；缺漏不補0）',automargin=True)
    return fig

def coating_efficiency(g,tq,phases):
    base=tq['逐次異常明細']
    faults=tq['已定位異常來源']
    rows=[]; monthly=[]; overall=[]
    def summarize(b,e,h):
        hits=b.merge(h[TRIAL_KEY].drop_duplicates(),on=TRIAL_KEY,how='inner')
        affected=e[e['事件編號'].isin(hits['事件編號'])]
        known=int(e['試塗次數'].notna().sum()); n=len(b)
        k=len(hits); retry=int(hits['試塗序次'].gt(1).sum())
        timed,paired,npaired,mpaired,avg=paired_stop_totals(matched_downtime_rows(affected,b))
        valid_time=timed['_minutes']
        return {'已知試塗次數案件':known,'已知總試塗次數':n,'相關案件數':len(affected),
                '相關試塗次數':k,'相關再試次數':retry,
                '相關試塗率 (%)':100*k/n if n else np.nan,
                '相關NG次數':int(hits['試塗結果'].eq('NG').sum()),'相關OK次數':int(hits['試塗結果'].eq('OK').sum()),
                '停機有效相關案件':len(valid_time),
                '關聯總停機 (min)':valid_time.sum() if len(valid_time) else np.nan,
                '可配對實際試塗次數':npaired,'可配對關聯停機 (min)':mpaired,
                '關聯平均停機 (min/次)':avg,
                '最長關聯整筆停機 (min)':valid_time.max()}
    for phase in phases:
        b=base[base['改善階段'].eq(phase)]; e=g[g['改善階段'].eq(phase)]
        timed,paired,npaired,mpaired,avg=paired_stop_totals(matched_downtime_rows(e,b))
        t=timed['_minutes']
        known=e['試塗次數'].dropna()
        overall.append({'改善階段':phase,'案件數':len(e),'已知次數案件':len(known),'實際已知試塗次數':len(b),
                        '停機有效案件':len(t),'總停機 (min)':t.sum() if len(t) else np.nan,
                        '可配對實際試塗次數':npaired,'可配對停機 (min)':mpaired,
                        '平均停機 (min/次)':avg,'最長整筆停機 (min)':t.max()})
        for label in ANALYSIS_COATS:
            f=faults[faults['異常塗層'].isin(TRIAL_LAYERS[label]) & faults['改善階段'].eq(phase)]
            rows.append({'塗層':label,'改善階段':phase,**summarize(b,e,f)})
            for month,em in e.groupby(e[DATE].dt.to_period('M')):
                bm=b[b['事件編號'].isin(em['事件編號'])]
                fm=f[f['事件編號'].isin(em['事件編號'])]
                monthly.append({'塗層':label,'改善階段':phase,'月份':str(month),**summarize(bm,em,fm)})
    frame=pd.DataFrame(rows); compare=[]
    for label,h in frame.groupby('塗層',sort=False):
        by=h.set_index('改善階段')
        for metric in ('相關試塗次數','相關試塗率 (%)','關聯平均停機 (min/次)','最長關聯整筆停機 (min)'):
            a=by.loc[phases[0],metric]; z=by.loc[phases[-1],metric]
            compare.append({'塗層':label,'指標':metric,phases[0]:a,phases[-1]:z,'改善幅度 (%)':100*(a-z)/a if pd.notna(a) and pd.notna(z) and a>0 else np.nan})
    monthly_counts=monthly_trial_counts(tq,phases)
    downtime=monthly_downtime(g,tq,phases)
    return {'Task2_塗層效率':frame,'Task2_整體效率':pd.DataFrame(overall),'Task2_月別效率':pd.DataFrame(monthly),'Task2_改善幅度':pd.DataFrame(compare),
            'Task2_月別實際試塗':monthly_counts,'Task2_階段月均試塗':monthly_trial_summary(monthly_counts,phases),
            'Task2_月別停機時間':downtime,'Task2_階段月均停機':monthly_downtime_summary(downtime,phases),
            'Task2_月別試塗與停機':monthly_combined_data(monthly_counts,downtime,phases)}

def coating_quality(tq,phases):
    b=tq['逐次異常明細']; f=tq['已定位異常來源']; out=[]
    for label in TRIAL_LAYERS:
        layer=f[f['異常塗層'].isin(TRIAL_LAYERS[label])]
        cats=['全部處理項目']+sorted(layer['異常內容'].unique())
        for phase in phases:
            trials=b[b['改善階段'].eq(phase)]; first=trials[trials['試塗序次'].eq(1)&trials['試塗結果'].isin(['OK','NG'])]
            known=len(trials); data=layer[layer['改善階段'].eq(phase)]
            for cat in cats:
                h=data if cat=='全部處理項目' else data[data['異常內容'].eq(cat)]
                observed=trials.merge(h[TRIAL_KEY].drop_duplicates(),on=TRIAL_KEY,how='inner')
                n=len(observed); ng=int(observed['試塗結果'].eq('NG').sum()); ok=int(observed['試塗結果'].eq('OK').sum())
                first_ng=int((observed['試塗序次'].eq(1)&observed['試塗結果'].eq('NG')).sum())
                purpose_only=h[h['層別判定'].isin([IMPROVEMENT_RULE,FINAL_REASON_RULE,THICKNESS_CHAIN_RULE])]
                actual=h[~h['層別判定'].isin([IMPROVEMENT_RULE,FINAL_REASON_RULE,THICKNESS_CHAIN_RULE])]
                actualkeys=set(actual[TRIAL_KEY].itertuples(index=False,name=None))
                direct_ng=len(actualkeys & set(observed.loc[observed['試塗結果'].eq('NG'),TRIAL_KEY].itertuples(index=False,name=None)))
                out.append({'塗層':label,'異常項目':cat,'改善階段':phase,'總試塗次數':known,'相關試塗次數':n,
                            '相關試塗率 (%)':100*n/known if known else np.nan,
                            '相關NG次數':ng,'相關OK次數':ok,'相關未確認次數':n-ng-ok,
                            '相關NG率 (%)':100*ng/known if known else np.nan,
                            '當次有異常依據且NG次數':direct_ng,'首次相關NG次數':first_ng,
                            '首次已知結果案件':len(first),'首次相關NG率 (%)':100*first_ng/len(first) if len(first) else np.nan})
    return pd.DataFrame(out)

# V31 decision views use the V30 trial ledger without changing parsing.
# Strict evidence excludes carried purposes, OK adjustment purposes and
# thickness-chain layer attribution without independent same-trial layer evidence.
DECISION_PURPOSE_RULES={IMPROVEMENT_RULE,FINAL_REASON_RULE,OK_ADJUST_RULE,THICKNESS_CHAIN_RULE}
DECISION_NOTE='當次有異常依據且NG率＝該層當次有異常依據且整次NG的試塗次數 ÷ 同範圍OK／NG已知試塗次數；排除僅改善／沿用目的。非塗層獨立檢驗不良率；推定歸屬仍依Task 1證據。未定位、次數或結果未確認不補零。'
DECISION_WORK_NOTE='同一塗層、同一次試塗只進入一類：結果未確認優先分列；其餘依當次異常NG、當次其他紀錄、僅改善／延續目的分類。兩層同次可能重疊，不能直接相加。'
DECISION_SAMPLE=5  # visual warning only, not a statistical significance threshold
DECISION_GROUPS=['當次異常依據且NG','僅改善／延續目的','其他當次紀錄（OK）','相關結果未確認']
DECISION_COLORS=['#c65c4b','#d69a3d','#397fbe','#a6aeb8']

def decision_analysis(tq,phases):
    """One trial key per layer/item/code; known outcomes are the rate denominator."""
    b=tq['逐次異常明細'].drop_duplicates(TRIAL_KEY).copy()
    f=tq['已定位異常來源'].copy()
    cols=['塗層','項目','改善階段','已知試塗','結果已知','結果未確認','相關試塗','相關試塗率 (%)','當次異常NG','當次異常NG率 (%)',*DECISION_GROUPS,'首次已知結果','首次當次異常NG','首次當次異常NG率 (%)']
    blocks={'總覽':[],'異常':[],'色號':[],'色號異常':[]}
    def keys(frame): return set(frame[TRIAL_KEY].itertuples(index=False,name=None))
    def record(label,item,ph,base,hit):
        allk=keys(base); valid=keys(base[base['試塗結果'].isin(['OK','NG'])]); ng=keys(base[base['試塗結果'].eq('NG')])
        first=keys(base[base['試塗序次'].eq(1)&base['試塗結果'].isin(['OK','NG'])])
        related=keys(hit)&allk
        actual=keys(hit[~hit['層別判定'].isin(DECISION_PURPOSE_RULES)])&related
        direct=actual&ng
        unknown=related-valid; purpose=(related-actual)&valid; other=(actual&valid)-direct
        return dict(zip(cols,[label,item,ph,len(allk),len(valid),len(allk-valid),len(related),100*len(related)/len(allk) if allk else np.nan,len(direct),100*len(direct)/len(valid) if valid else np.nan,len(direct),len(purpose),len(other),len(unknown),len(first),len(first&direct),100*len(first&direct)/len(first) if first else np.nan]))
    for label,layers in TRIAL_LAYERS.items():
        lf=f[f['異常塗層'].isin(layers)]
        cats=sorted(lf['異常內容'].dropna().unique())
        field={'面漆 Topcoat':'面漆代碼','底漆 Primer coat':'底漆代碼'}.get(label)
        codes=[]
        if field and field in b:
            codevals=b[field].map(norm)
            codes=sorted({c for c in codevals if c and ' / ' not in c and valid_material_code(c)})
        for ph in phases:
            bb=b[b['改善階段'].eq(ph)]; ff=lf[lf['改善階段'].eq(ph)]
            blocks['總覽'].append(record(label,label,ph,bb,ff))
            for cat in cats:
                blocks['異常'].append(record(label,cat,ph,bb,ff[ff['異常內容'].eq(cat)]))
            for code in codes:
                cb=bb[bb[field].map(norm).eq(code)]
                cf=ff.merge(cb[TRIAL_KEY],on=TRIAL_KEY,how='inner')
                blocks['色號'].append(record(label,code,ph,cb,cf))
                # Report only deviations actually documented for a code in either period;
                # empty zero records are harmless and allow comparison with data coverage.
                for cat in cats:
                    row=record(label,code+'｜'+cat,ph,cb,cf[cf['異常內容'].eq(cat)])
                    row['塗料代碼']=code; row['異常項目']=cat; blocks['色號異常'].append(row)
    return {k:pd.DataFrame(v,columns=cols+(['塗料代碼','異常項目'] if k=='色號異常' else [])) for k,v in blocks.items()}

def decision_rank(frame,phases,small_n=None,metric='當次異常NG率 (%)',count='當次異常NG',denom='結果已知'):
    """Keep one-period and zero-baseline cases distinct; no unsupported improvement claims."""
    cols=['項目',*phases,'首末差值（百分點）','相對下降 (%)','末期NG次數','首期N','末期N','判讀']
    out=[]
    for item,h in frame.groupby('項目',sort=False):
        ix=h.set_index('改善階段').reindex(phases)
        a,z=ix[metric].iloc[0],ix[metric].iloc[-1]
        na,nz=ix[denom].iloc[0],ix[denom].iloc[-1]
        ka,kz=ix[count].iloc[0],ix[count].iloc[-1]
        row={'項目':item}
        for ph,r in ix.iterrows():
            row[ph]=f"{int(r[count])}/{int(r[denom])} ({r[metric]:.2f}%)" if pd.notna(r[metric]) and pd.notna(r[denom]) and r[denom]>0 else '—'
        if pd.isna(a) or pd.isna(z):
            status='僅單期／資料不足'
        elif small_n and min(na,nz)<small_n:
            status=f'樣本少（N<{small_n}）'
        elif z>a+1e-9: status='上升｜優先追蹤'
        elif z>0 and z<a-1e-9: status='下降｜仍有NG紀錄'
        elif z>0: status='持續存在｜優先追蹤'
        elif a>0: status='末期無NG紀錄'
        else: status='兩期無NG紀錄'
        row.update({'首末差值（百分點）':z-a if pd.notna(a) and pd.notna(z) else np.nan,'相對下降 (%)':(a-z)/a*100 if pd.notna(a) and pd.notna(z) and a>0 else np.nan,'末期NG次數':kz if pd.notna(z) else np.nan,'首期N':na,'末期N':nz,'判讀':status,'_after':z,'_before':a})
        out.append(row)
    if not out: return pd.DataFrame(columns=cols)
    return pd.DataFrame(out).sort_values(['_after','末期NG次數','_before','項目'],ascending=[False,False,False,True],na_position='last').drop(columns=['_after','_before']).reset_index(drop=True)[cols]

def decision_rate_fig(go,frame,phases,title,metric='當次異常NG率 (%)',count='當次異常NG',denom='結果已知',max_items=8,small_n=None):
    """Aligned rates with explicit k/N, signed percentage-point delta, missing shown as dash."""
    rank=decision_rank(frame,phases,small_n,metric,count,denom)
    if rank.empty: return None
    items=rank['項目'].head(max_items).tolist()
    h=frame[frame['項目'].isin(items)]
    if not h[metric].notna().any(): return None
    tags={}
    for _,r in rank.iterrows():
        d=r['首末差值（百分點）']
        tag=r['項目']+(' *' if small_n and (pd.isna(r['首期N']) or pd.isna(r['末期N']) or min(r['首期N'],r['末期N'])<small_n) else '')
        tags[r['項目']]=tag+(f'｜差 {d:+.2f} 百分點' if pd.notna(d) else '｜Δ —')
    # One row per category. Consistent phase colors across all decision charts.
    colors=[PHASE_COLORS[0],PHASE_COLORS[-1]] if len(phases)==2 else PHASE_COLORS
    fig=go.Figure()
    for ph,color in zip(phases,colors):
        z=h[h['改善階段'].eq(ph)].set_index('項目').reindex(items)
        labels=[f'{v:.2f}% ({int(k)}/{int(n)})' if pd.notna(v) and pd.notna(n) and n>0 else '—' for v,k,n in zip(z[metric],z[count],z[denom])]
        fig.add_bar(name=ph,y=[tags[i] for i in items],x=z[metric],orientation='h',marker_color=color,text=labels,textposition='outside',cliponaxis=False,hovertemplate='%{y}<br>%{text}<extra>%{fullData.name}</extra>')
    fig.update_layout(title=dict(text=title,x=.5),template='plotly_white',barmode='group',height=max(340,100*len(items)+120),margin=dict(l=25,r=130,t=100,b=55),legend=dict(orientation='h',x=.5,xanchor='center',y=1.04,yanchor='bottom'),font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=13),bargap=.28)
    fig.update_xaxes(range=[0,100],ticksuffix='%',title=metric,automargin=True)
    fig.update_yaxes(categoryorder='array',categoryarray=[tags[i] for i in items[::-1]],automargin=True)
    return fig

def decision_matrix_data(frame,phases,small_n=None):
    """Use the same V31 rates and counts; never convert absent observations to zero."""
    cols=['項目','首期NG','首期N','末期NG','末期N','首期NG率','末期NG率','差值（百分點）','方向']
    rows=[]; excluded=[]
    if len(phases)<2: return pd.DataFrame(columns=cols),pd.DataFrame(columns=['項目','未納入原因'])
    for name,h in frame.groupby('項目',sort=False):
        ix=h.set_index('改善階段').reindex([phases[0],phases[-1]])
        a,z=ix.iloc[0],ix.iloc[-1]
        vals=[a['當次異常NG率 (%)'],z['當次異常NG率 (%)'],a['結果已知'],z['結果已知'],a['當次異常NG'],z['當次異常NG']]
        if not all(pd.notna(v) and np.isfinite(v) for v in vals) or min(vals[2:4])<=0:
            excluded.append({'項目':name,'未納入原因':'僅單期／無有效分母'}); continue
        if small_n and min(vals[2:4])<small_n:
            excluded.append({'項目':name,'未納入原因':f'少樣本（N<{small_n}）'}); continue
        before,after,na,nz,ka,kz=vals
        d=float(after-before)
        direction='改善' if d<-1e-9 else '惡化' if d>1e-9 else '無變化'
        rows.append(dict(zip(cols,[name,int(ka),int(na),int(kz),int(nz),float(before),float(after),d,direction])))
    return pd.DataFrame(rows,columns=cols),pd.DataFrame(excluded,columns=['項目','未納入原因'])

# V34: same known-outcome NG rates, displayed as direct before/after
# comparisons and relative improvement. No change to trial parsing or counts.
DECISION_DUMBBELL_NOTE='藍灰空心點＝首期，金色實心點＝末期；綠線＝下降，紅線＝上升。N為已知OK／NG試塗次數；比率僅作描述性比較，樣本少時不宜直接判定改善。滑鼠可查各項NG次數與分母。'
DECISION_RELATIVE_NOTE='改善幅度＝（首期NG率－末期NG率）÷首期NG率×100%；綠色改善，紅色惡化。圖中僅顯示有變化且可計算的項目；新增異常及無變化另表列示。'

def decision_relative_data(frame,phases):
    data,excluded=decision_matrix_data(frame,phases)
    data=data.copy()
    before=data['首期NG率']; after=data['末期NG率']
    data['改善成效 (%)']=100*(before-after)/before.where(before.gt(0))
    data.loc[before.eq(0)&after.eq(0),'改善成效 (%)']=0.0
    data.loc[before.eq(0)&after.gt(0),'方向']='新增異常'
    return data,excluded

def decision_compare_order(data,kind):
    if kind=='dumbbell':
        return data.sort_values(['末期NG率','首期NG率','項目'],ascending=[False,False,True])
    return data.sort_values(['改善成效 (%)','末期NG率','項目'],ascending=[False,False,True],na_position='last')

def decision_compare_hover(r,phases):
    return (f"{r['項目']}<br>{phases[0]}：{r['首期NG']}/{r['首期N']} ({r['首期NG率']:.2f}%)"
            f"<br>{phases[-1]}：{r['末期NG']}/{r['末期N']} ({r['末期NG率']:.2f}%)")

def decision_dumbbell_fig(go,frame,phases,coat,data=None,suffix=''):
    """Compact chart with a fixed numeric column per period, avoiding marker-label collisions."""
    if data is None: data,_=decision_relative_data(frame,phases)
    if data.empty: return None
    data=decision_compare_order(data,'dumbbell').reset_index(drop=True)
    fig=go.Figure()
    for direction,color in [('改善','#27876c'),('惡化','#c65c4b'),('新增異常','#c65c4b'),('無變化','#a1aab3')]:
        xx=[]; yy=[]
        for i,r in data[data['方向'].eq(direction)].iterrows():
            xx.extend([r['首期NG率'],r['末期NG率'],None]); yy.extend([i,i,None])
        if xx: fig.add_scatter(x=xx,y=yy,mode='lines',line=dict(color=color,width=2.4),showlegend=False,hoverinfo='skip')
    ys=list(range(len(data)))
    hover=[decision_compare_hover(r,phases) for _,r in data.iterrows()]
    # The numeric labels occupy their own fixed columns, not the data coordinates.
    # Even identical or nearly identical percentages cannot overlap.
    for col,ncol,ph,color,size,symbol,xtext,glyph in [
        ('首期NG率','首期N',phases[0],'#64748b',12,'circle-open',.25,'○'),
        ('末期NG率','末期N',phases[-1],'#c0872f',8,'circle',.75,'●')]:
        fig.add_scatter(x=data[col],y=ys,mode='markers',name=ph,
            marker=dict(size=size,color=color,symbol=symbol,line=dict(width=2,color=color)),
            hovertext=hover,hovertemplate='%{hovertext}<extra></extra>',cliponaxis=False,showlegend=False)
        fig.add_scatter(x=[xtext]*len(data),y=ys,xaxis='x2',mode='text',showlegend=False,
            text=[f'{v:.2f}%' for v in data[col]],textposition='middle center',
            textfont=dict(size=13,color=color),hovertext=hover,hovertemplate='%{hovertext}<extra></extra>')
        ns=data[ncol].astype(int)
        nlabel=f'N={ns.iloc[0]}' if ns.nunique()==1 else f'N={ns.min()}–{ns.max()}'
        fig.add_annotation(x=xtext,y=1.025,xref='x2',yref='paper',text=f'<b>{glyph} {ph}</b><br>{nlabel}',
            xanchor='center',yanchor='bottom',showarrow=False,align='center',font=dict(size=12,color=color))
    mx=float(max(data['首期NG率'].max(),data['末期NG率'].max()))
    step=1 if mx<=5 else 2 if mx<=10 else 5 if mx<=30 else 10 if mx<=60 else 20
    top=max(step,step*int(np.ceil(mx/step)))
    pad=max(step*.35,top*.035)
    fig.update_layout(title=dict(text=coat+'｜改善前後異常率對比圖'+suffix,x=.5,y=.99,yanchor='top',font=dict(size=15)),
        template='plotly_white',height=max(240,29*len(data)+118),
        margin=dict(l=32,r=18,t=78,b=40),showlegend=False,
        font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=12),hovermode='closest',
        xaxis2=dict(domain=[.65,1],range=[0,1],visible=False,fixedrange=True,anchor='y'))
    fig.layout.xaxis.update(domain=[0,.63],range=[-pad,top+pad],tickmode='array',tickvals=list(range(0,top+1,step)),ticksuffix='%',
        title=dict(text='當次異常NG率 (%)',font=dict(size=12)),automargin=True,zeroline=False)
    fig.update_yaxes(range=[len(data)-.5,-.5],tickmode='array',tickvals=ys,ticktext=data['項目'].tolist(),
        tickfont=dict(size=12),automargin=True,showgrid=True,gridcolor='#edf0f2',zeroline=False)
    return fig

def decision_relative_groups(data):
    """Separate genuine relative changes from zero-baseline and unchanged records."""
    changed=data[data['方向'].isin(['改善','惡化']) & data['改善成效 (%)'].notna()].copy()
    other=data[data['方向'].isin(['新增異常','無變化'])].copy()
    other=other.sort_values(['方向','末期NG率','項目'],ascending=[True,False,True])
    return changed,other

def decision_relative_other_table(data,phases):
    """Preserve all values and actual denominators outside the change chart."""
    _,other=decision_relative_groups(data)
    out=[]
    for _,r in other.iterrows():
        out.append({'異常項目':r['項目'],
            phases[0]:f"{r['首期NG率']:.2f}% ({int(r['首期NG'])}/{int(r['首期N'])})",
            phases[-1]:f"{r['末期NG率']:.2f}% ({int(r['末期NG'])}/{int(r['末期N'])})",
            '判讀':r['方向']})
    return pd.DataFrame(out,columns=['異常項目',phases[0],phases[-1],'判讀'])

def decision_delta_fig(go,frame,phases,coat,data=None,suffix=''):
    """Compact bars only; zero-baseline and unchanged cases belong in the related table."""
    if data is None: data,_=decision_relative_data(frame,phases)
    data,_=decision_relative_groups(data)
    if data.empty: return None
    data=decision_compare_order(data,'relative').reset_index(drop=True)
    delta=data['改善成效 (%)']
    lo=min(0.,float(delta.min())); hi=max(0.,float(delta.max()))
    span=max(20.,hi-lo)
    texts=[f"{r['方向']} {abs(r['改善成效 (%)']):.2f}%" for _,r in data.iterrows()]
    hover=[decision_compare_hover(r,phases)+'<br>'+label for (_,r),label in zip(data.iterrows(),texts)]
    labels=[f"{r['項目']}｜{r['首期NG率']:.2f}% → {r['末期NG率']:.2f}%" for _,r in data.iterrows()]
    fig=go.Figure()
    fig.add_bar(x=delta,y=list(range(len(data))),orientation='h',
        marker_color=['#27876c' if d=='改善' else '#c65c4b' for d in data['方向']],
        text=texts,textfont=dict(size=12),textposition='outside',cliponaxis=False,showlegend=False,
        hovertext=hover,hovertemplate='%{hovertext}<extra></extra>')
    fig.add_shape(type='line',x0=0,x1=0,y0=0,y1=1,yref='paper',line=dict(color='#87939f',width=1.2),layer='below')
    fig.update_layout(title=dict(text=coat+'｜各異常項目改善成效（%）'+suffix,x=.5,y=.98,yanchor='top',font=dict(size=15)),
        template='plotly_white',height=max(235,34*len(data)+105),margin=dict(l=35,r=45,t=49,b=56),
        font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=12),showlegend=False,bargap=.42)
    fig.update_xaxes(range=[lo-span*.22,hi+span*.26],title='相對改善幅度（%）：正值改善／負值惡化',
        ticksuffix='%',automargin=True,zeroline=False)
    fig.update_yaxes(range=[len(data)-.5,-.5],tickmode='array',tickvals=list(range(len(data))),ticktext=labels,
        tickfont=dict(size=12),automargin=True,showgrid=False,zeroline=False)
    return fig

def decision_comparison_pages(go,frame,phases,coat,kind,page_size=None):
    """Same visual factories in PPT; break long plots into readable slides, no missing items."""
    data,_=decision_relative_data(frame,phases)
    if kind=='relative': data,_=decision_relative_groups(data)
    data=decision_compare_order(data,kind)
    factory=decision_dumbbell_fig if kind=='dumbbell' else decision_delta_fig
    if page_size is None: page_size=15 if kind=='dumbbell' else 12
    n=len(data); pages=int(np.ceil(n/page_size))
    for j in range(pages):
        suffix=f'（{j+1}/{pages}）' if pages>1 else ''
        yield factory(go,frame,phases,coat,data=data.iloc[j*page_size:(j+1)*page_size],suffix=suffix)

def decision_quality_charts(st,go,dec,phases,key_prefix='t3_quality',combined=False):
    """Two rate comparisons, without a low-coverage priority matrix."""
    st.subheader('改善成效｜異常率比較')
    if combined:
        st.caption('以下圖表僅使用試塗紀錄（全部訂單類型）。生產量分母缺少，不混入NG率；生產及試塗異常仍保留於各期綜合Pareto。')
    else:
        st.caption('以各階段已知OK／NG試塗次數為分母，不直接比較異常總次數。')
    label=st.radio('分析塗層',ANALYSIS_COATS,horizontal=True,key=key_prefix+'_coat')
    st.caption('底漆 Primer coat＝正面底漆；背面底漆獨立統計。')
    raw=dec['異常'][dec['異常']['塗層'].eq(label)]
    active=raw.groupby('項目')['當次異常NG'].sum()
    strict=raw[raw['項目'].isin(active[active.gt(0)].index)]
    st.markdown('#### 改善前後異常率對比圖')
    decision_show(st,decision_dumbbell_fig(go,strict,phases,label),key_prefix+'_defect')
    st.caption(DECISION_DUMBBELL_NOTE)
    st.markdown('#### 各異常項目改善成效（%）')
    relative,excluded_defects=decision_relative_data(strict,phases)
    changed,other=decision_relative_groups(relative)
    if not changed.empty:
        decision_show(st,decision_delta_fig(go,strict,phases,label,data=changed),key_prefix+'_delta')
    else:
        st.info('無可計算且有變化的異常項目；新增異常或無變化請查看下方。')
    st.caption(DECISION_RELATIVE_NOTE+' 樣本數差異大時，須搭配各期N及NG次數判讀。')
    if not other.empty:
        new=other[other['方向'].eq('新增異常')]
        same=other[other['方向'].eq('無變化')]
        st.caption(f'另列：新增異常 {len(new)} 項｜無變化 {len(same)} 項。首期未記錄NG不代表真實發生率為零。')
        with st.expander(f'新增異常／無變化明細（{len(other)}項）'):
            st.dataframe(decision_relative_other_table(relative,phases),hide_index=True,use_container_width=True)
            st.caption('新增異常＝首期0%且末期有NG紀錄，無法計算相對變化率；不是0%改善。')
    if not excluded_defects.empty:
        with st.expander('無法比較的異常項目及原因'):
            st.dataframe(excluded_defects,hide_index=True,use_container_width=True)


def stacked_count_fig(go,labels,series,title,ytitle,suffix,height=435):
    """Unrotated labels: thick segments at center, thin segments at right
    with separated callouts. All positive counts remain visible in App/PPT."""
    x=list(range(len(labels)))
    matrix=np.array([np.asarray(v,dtype=float) for _,_,v in series])
    totals=matrix.sum(axis=0)
    peak=max(1.,float(totals.max()))
    width=.50
    gap=peak*.105
    threshold=peak*.10
    high=peak*1.24
    fig=go.Figure()
    for j,(name,color,values) in enumerate(series):
        fig.add_bar(x=x,y=matrix[j].tolist(),width=width,name=name,marker_color=color,
                    customdata=labels,hovertemplate='%{customdata}<br>%{fullData.name}：%{y:.0f}次<extra></extra>')
    for i,total in enumerate(totals):
        bottom=0.
        callouts=[]
        for j,(name,color,values) in enumerate(series):
            value=float(matrix[j,i])
            mid=bottom+value/2
            bottom+=value
            if value<=0: continue
            if value>=threshold:
                ink='#243746' if color in ('#d69a3d','#a6aeb8') else '#ffffff'
                fig.add_annotation(x=i,y=mid,text=str(int(value)),showarrow=False,
                                   xanchor='center',yanchor='middle',textangle=0,
                                   font=dict(size=14,color=ink))
            else:
                callouts.append((mid,value,color))
        # Callouts occupy a different horizontal lane from centered labels.
        # Space them in the vertical direction, preserving stack order.
        last=-gap
        for mid,value,color in callouts:
            level=max(mid,last+gap)
            last=level
            high=max(high,level+peak*.11)
            fig.add_shape(type='line',x0=i+width/2,y0=mid,x1=i+.33,y1=level,
                          xref='x',yref='y',line=dict(color=color,width=1.4))
            fig.add_annotation(x=i+.35,y=level,text=str(int(value)),showarrow=False,
                               xanchor='left',yanchor='middle',textangle=0,
                               font=dict(size=14,color='#203344'))
        if total>0:
            fig.add_annotation(x=i,y=float(total)+peak*.045,text=f'<b>{int(total)}{suffix}</b>',
                               showarrow=False,xanchor='center',yanchor='middle',
                               textangle=0,font=dict(size=14,color='#203344'))
    fig.update_layout(title=dict(text=title,x=.5),barmode='stack',template='plotly_white',
                      height=height,margin=dict(l=62,r=52,t=100,b=70),
                      legend=dict(orientation='h',x=.5,xanchor='center',y=1.07,yanchor='bottom'),
                      font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=13))
    fig.update_xaxes(tickmode='array',tickvals=x,ticktext=labels,
                     range=[-.53,len(x)-.15],fixedrange=True)
    fig.update_yaxes(title=ytitle,range=[0,high],tickformat='d')
    return fig


def decision_work_fig(go,frame,phases,coats=None):
    coats=MAIN_COATS if coats is None else coats
    h=frame[frame['塗層'].isin(coats)]
    if h.empty or not h['相關試塗'].gt(0).any(): return None
    order=[(coat,ph) for coat in coats for ph in phases]
    h=h.set_index(['塗層','改善階段']).reindex(order)
    labels=[coat.split()[0]+'｜'+ph for coat,ph in order]
    series=[(field,color,h[field].fillna(0).tolist()) for field,color in zip(DECISION_GROUPS,DECISION_COLORS)]
    return stacked_count_fig(go,labels,series,
        ('面漆／底漆' if len(coats)>1 else coats[0])+'｜異常與改善試塗負荷',
        '試塗次數（次）','次')

def decision_show(st,fig,key):
    if fig is not None: st.plotly_chart(fig,use_container_width=True,key=key,config={'displaylogo':False,'toImageButtonOptions':{'format':'png','scale':2,'filename':key}})
    else: st.info('無足夠的有效紀錄。')

def decision_findings(frame,phases,limit=3):
    """Specific observed post-period issues, not inferred causal recommendations."""
    h=frame[frame['改善階段'].eq(phases[-1])&frame['當次異常NG'].gt(0)].sort_values(['當次異常NG','當次異常NG率 (%)'],ascending=False).head(limit)
    return '末期仍有NG紀錄：'+'；'.join(f"{r['項目']} {int(r['當次異常NG'])}/{int(r['結果已知'])}次 ({r['當次異常NG率 (%)']:.2f}%)" for _,r in h.iterrows()) if len(h) else '末期未見已定位之當次異常NG紀錄；不代表零缺陷。'

def combined_source_fig(go,h,phases,coat):
    if h.empty: return None
    q=h.groupby('改善階段')[['試塗次數','生產次數']].sum().reindex(phases,fill_value=0)
    series=[(col,color,q[col].tolist()) for col,color in [('試塗次數','#397fbe'),('生產次數','#32978c')]]
    return stacked_count_fig(go,list(phases),series,coat+'｜試塗與生產異常項次',
                             '記錄項次（次）','項次')

def phase_metric_fig(go,frame,phases,metric,title,percent=False):
    f=frame.set_index('改善階段').reindex(phases)
    y=pd.to_numeric(f[metric],errors='coerce')
    if not y.notna().any(): return
    fig=go.Figure(go.Bar(x=phases,y=y,text=[f'{v:.2f}'+('%' if percent else '') if pd.notna(v) else '' for v in y],
                         textposition=['inside' if percent and pd.notna(v) and v>=90 else 'outside' for v in y],cliponaxis=False,marker_color=['#64748b','#3087a8','#d79b3e'][:len(phases)]))
    fig.update_layout(title=title,template='plotly_white',height=330,margin=dict(t=65,b=50,l=30,r=25),
                      font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial'),yaxis_title='%' if percent else metric)
    if percent: fig.update_yaxes(range=[0,100],ticksuffix='%')
    else:
        maxv=y.max()
        if pd.notna(maxv): fig.update_yaxes(range=[0,max(1,maxv*1.22)])
    return fig

def phase_metric_chart(st,go,frame,phases,metric,title,key,percent=False):
    fig=phase_metric_fig(go,frame,phases,metric,title,percent)
    if fig is not None: st.plotly_chart(fig,use_container_width=True,key=key,config={'displaylogo':False,'toImageButtonOptions':{'format':'png','scale':2,'filename':key}})

def task1_data_view(st,ed,links,details,candidates,audit):
    """One standardized trial ledger for verification and export; no phase charts."""
    g=ed[ed['納入分析'].fillna(False)&ed[DATE].notna()].copy()
    g['改善階段']='整體期間'
    ll=links[links['事件編號'].isin(g['事件編號'])]
    dd=details[details['事件編號'].isin(g['事件編號'])]
    @st.cache_data(show_spinner=False)
    def load_trial_data(events,source,observations,version):
        ledger=trial_ledger(events,observations,source)
        faults,_=extract_faults(events,source,observations)
        return trial_quality_analysis(events,ledger,faults,['整體期間'],extract_trial_adjustments(events,source),detail_only=True)
    with st.spinner('整理每次實際試塗、結果、面漆／底漆處理項目及來源…'):
        tq=load_trial_data(g,ll,dd,APP_VERSION)
    base=tq['逐次異常明細']; ft=tq['已定位異常來源']
    st.subheader('逐次試塗資料')
    st.caption(f'已納入 {len(g)} 件；已知試塗 {len(base)} 次；次數待確認 {len(tq["次數未確認案件"])} 件。每列為一次實際試塗。')
    c1,c2,c3=st.columns(3)
    typ=c1.selectbox('訂單類型',['全部訂單',NORMAL,MULTI],key='t1_review_type')
    result=c2.selectbox('試塗結果',['全部結果','OK','NG',UNKNOWN],key='t1_review_result')
    query=c3.text_input('搜尋訂單／事件／面漆代碼／批號',key='t1_review_search')
    show=base.copy()
    if typ!='全部訂單': show=show[show['訂單類型'].eq(typ)]
    if result!='全部結果': show=show[show['試塗結果'].eq(result)]
    if query:
        mask=pd.Series(False,index=show.index)
        for col in ['訂單號碼','事件編號','面漆代碼','本次面漆批號','底漆代碼']:
            mask|=show[col].fillna('').astype(str).str.contains(query,case=False,regex=False)
        show=show[mask]
    st.caption(f'符合篩選：{len(show)} 次')
    st.dataframe(compact_trial_view(show).drop(columns='改善階段'),hide_index=True,use_container_width=True,height=540,
                 column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD'),
                                '面漆處理項目 Topcoat':st.column_config.TextColumn(width='medium'),
                                '底漆處理項目 Primer':st.column_config.TextColumn(width='medium')})
    with st.expander('原始備註與逐次判定依據'):
        st.dataframe(show[TRIAL_KEY+['試塗結果','結果依據','原始列號','試塗證據']],hide_index=True,use_container_width=True)
        st.dataframe(ft.merge(show[TRIAL_KEY],on=TRIAL_KEY,how='inner'),hide_index=True,use_container_width=True)
    with st.expander('待確認資料'):
        for name,frame in [('試塗次數待確認',tq['次數未確認案件']),('結果待確認',base[base['試塗結果'].eq(UNKNOWN)]),
                           ('未定位異常',tq['未定位異常']),('未定位調整',tq['未定位調整']),
                           ('層別未明／製程／背面漆',ft[~ft['異常塗層'].isin(('面漆','底漆','背底漆'))])]:
            st.markdown('**'+name+'**')
            if frame.empty: st.caption('無紀錄')
            else: st.dataframe(frame,hide_index=True,use_container_width=True,column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')} if DATE in frame.columns else None)
    with st.expander('完整擷取資料'):
        st.dataframe(show,hide_index=True,use_container_width=True,column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')})
        st.dataframe(pd.DataFrame([audit]),hide_index=True,use_container_width=True)
    report={'逐次試塗簡表':compact_trial_view(base).drop(columns='改善階段'),**tq,
            **event_export_tables(ed),'原始試塗片段':dd,'PVF來源紀錄':ll,'PVF待核對':candidates,'處理方法':TASK1_METHODS}
    st.download_button('下載 Task 1 整理後資料 Excel',excel_bytes(report),'43CP_PVF_Task1_資料整理.xlsx',type='primary')

PARETO_NOTE='Pareto分母為所選塗層、期間、計數方式的各異常項目次數總和；同一試塗同一項目只計一次（正面底漆與背面底漆分開）。柱＝各項次數／總項目次數；折線＝排序後累積占比，最後為100%。相關試塗包含後續OK處理目的；相關NG僅限整次NG，非各層獨立不合格率。'

def pareto_tables(tq,phases):
    """Deduplicate at trial × selected layer × issue; both OK and NG workloads
    or NG-only. Denominator is category hits, NOT total actual trials."""
    f=tq['已定位異常來源']; b=tq['逐次異常明細']
    cols=['塗層','改善階段','計數方式','異常項目','次數','占比 (%)','累積占比 (%)']
    out=[]
    for label,layers in TRIAL_LAYERS.items():
        for phase in phases:
            h=f[f['異常塗層'].isin(layers)&f['改善階段'].eq(phase)]
            direct=h[~h['層別判定'].isin(DECISION_PURPOSE_RULES)][TRIAL_KEY+['異常內容']].drop_duplicates().merge(b[TRIAL_KEY+['試塗結果']],on=TRIAL_KEY,how='inner',validate='many_to_one')
            h=h[TRIAL_KEY+['異常內容']].drop_duplicates().merge(b[TRIAL_KEY+['試塗結果']],on=TRIAL_KEY,how='inner',validate='many_to_one')
            for mode,data in [('相關試塗次數',h),('相關NG次數',h[h['試塗結果'].eq('NG')]),('當次異常依據且NG',direct[direct['試塗結果'].eq('NG')])]:
                counts=data.groupby('異常內容').size().rename('次數').reset_index().rename(columns={'異常內容':'異常項目'})
                if counts.empty: continue
                counts=counts.sort_values(['次數','異常項目'],ascending=[False,True]).reset_index(drop=True)
                total=int(counts['次數'].sum())
                counts['占比 (%)']=100*counts['次數']/total
                counts['累積占比 (%)']=(100*counts['次數'].cumsum()/total).clip(0,100)
                counts.loc[counts.index[-1],'累積占比 (%)']=100.0
                counts['塗層']=label; counts['改善階段']=phase; counts['計數方式']=mode
                out.append(counts[cols])
    return pd.concat(out,ignore_index=True) if out else pd.DataFrame(columns=cols)

def coating_pareto_fig(go,table,label,phase,mode):
    if table.empty: return None
    names=table['異常項目'].astype(str).tolist()
    pct=table['占比 (%)'].tolist()
    cumulative=table['累積占比 (%)'].tolist()
    n=table['次數'].astype(int).tolist()
    # Put individual shares and counts in the diagonal tick labels, not near
    # the bars or cumulative line. Preserve all categories and hover values.
    tick_labels=[f'{name}<br>{v:.2f}% ({k}次)' for name,v,k in zip(names,pct,n)]
    # For dense plots, label evenly spaced cumulative points plus the 80%
    # crossing and endpoint, retaining every value on hover.
    boundary=next((i for i,v in enumerate(cumulative) if v>=80),len(names)-1)
    stride=max(1,int(np.ceil(len(names)/10)))
    selected=set(range(0,len(names),stride))|{len(names)-1}
    if stride>1 and all(abs(boundary-i)>=stride for i in selected): selected.add(boundary)
    line_labels=[f'{v:.2f}%' if i in selected else '' for i,v in enumerate(cumulative)]
    fig=go.Figure()
    fig.add_bar(x=names,y=pct,name='異常占比',marker_color='#397fbe' if label=='面漆 Topcoat' else '#318b72',
                width=.62,customdata=n,
                hovertemplate='%{x}<br>異常占比：%{y:.2f}%<br>次數：%{customdata}次<extra></extra>')
    fig.add_scatter(x=names,y=cumulative,name='累積比例',mode='lines+markers+text',
                    line=dict(color='#d89537',width=2.5),marker=dict(size=8,color='#d89537'),
                    text=line_labels,textfont=dict(color='#bf842c',size=12 if len(names)<=10 else 10),
                    textposition=['bottom center' if v>=90 else 'top center' for v in cumulative],
                    cliponaxis=False,hovertemplate='%{x}<br>累積比例：%{y:.2f}%<extra></extra>')
    # Match the reference: clean plot, centered title, legend INSIDE the
    # upper-left corner (never above the plot where it overlaps the title).
    font_size=13 if len(names)<=10 else 11
    # CJK defect names can be long; reserve space for two rotated lines.
    longest=max(map(len,names),default=0)
    bottom=max(128,min(285,int(longest*font_size*.76)+58))
    fig.update_xaxes(type='category',categoryorder='array',categoryarray=names,
                     tickmode='array',tickvals=names,ticktext=tick_labels,tickangle=-45,
                     tickfont=dict(size=font_size),automargin=True,showline=True,
                     linecolor='#414141',linewidth=1,mirror=True,ticks='outside',ticklen=4)
    fig.update_yaxes(range=[0,100],tickvals=[0,20,40,60,80,100],ticksuffix='%',
                     title='異常占比／累積比例 (%)',showgrid=True,gridcolor='#e7e7e7',
                     zeroline=False,showline=True,linecolor='#414141',linewidth=1,
                     mirror=True,ticks='outside',ticklen=4,automargin=True)
    # In a strongly concentrated Pareto, the cumulative line may already be
    # near 100% in the leftmost category. Use clear space on the right instead.
    concentrated=len(names)>=3 and cumulative[min(1,len(names)-1)]>=85 and cumulative[0]>=65
    legend_pos=dict(x=.985,y=.50,xanchor='right',yanchor='middle') if concentrated else dict(x=.015,y=.975,xanchor='left',yanchor='top')
    fig.update_layout(title=dict(text=f'{label}｜{phase}｜異常 Pareto（{sum(n)} 項次）',
                                 x=.5,xanchor='center',y=.98,yanchor='top',font=dict(size=19)),
                      template='plotly_white',height=375+bottom,
                      margin=dict(l=66,r=26,t=66,b=bottom),
                      font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=13),
                      legend=dict(orientation='v',**legend_pos,
                                  traceorder='reversed',bgcolor='rgba(255,255,255,0.94)',
                                  bordercolor='#c7c7c7',borderwidth=1,font=dict(size=12)),
                      bargap=.36)
    return fig

def task3_pareto_view(st,go,tq,phases,label):
    st.subheader('異常 Pareto｜改善前後')
    c1,c2=st.columns(2)
    mode=c1.radio('統計方式',['當次異常依據且NG','相關試塗次數','相關NG次數'],horizontal=True,key='t3_pareto_mode')
    period=c2.radio('改善階段',['全部階段',*phases],horizontal=True,key='t3_pareto_period')
    p=pareto_tables(tq,phases)
    selected=p[p['塗層'].eq(label)&p['計數方式'].eq(mode)]
    shown=phases if period=='全部階段' else [period]
    columns=st.columns(len(shown)) if len(shown)==2 else [st]*len(shown)
    for phase,col in zip(shown,columns):
        h=selected[selected['改善階段'].eq(phase)]
        fig=coating_pareto_fig(go,h,label,phase,mode)
        if fig is None: col.info(phase+'：無已定位異常項目。')
        else: col.plotly_chart(fig,use_container_width=True,key='t3_pareto_'+phase,config={'displaylogo':False,'toImageButtonOptions':{'format':'png','scale':2,'filename':label+'_'+phase+'_Pareto'}})
    st.caption('當次異常依據且NG：不計僅改善／沿用目的；相關NG則可能含整次NG但該項僅為處理目的。')
    st.caption(PARETO_NOTE)
    with st.expander('Pareto 統計明細'):
        st.dataframe(selected.drop(columns=['塗層','計數方式']).round(2),hide_index=True,use_container_width=True)
    return p

def task2_view(st,go,g,tq,phases,eff):
    st.header('Task 2｜試塗效率改善分析')
    dec=decision_analysis(tq,phases)
    all_coats=dec['總覽'][dec['總覽']['塗層'].isin(MAIN_COATS)]
    st.subheader('改善前後｜面漆與底漆試塗負荷')
    decision_show(st,decision_rate_fig(go,all_coats,phases,'面漆／底漆｜異常相關試塗率',metric='相關試塗率 (%)',count='相關試塗',denom='已知試塗'),'t2_decision_rate')
    st.caption('相關試塗含處理前次異常而實行的OK試塗；各期間實際試塗分母不同，兩層可重疊。')
    overall=eff['Task2_整體效率'].set_index('改善階段').reindex(phases)
    summary=[]
    for field in ['實際已知試塗次數','總停機 (min)','平均停機 (min/次)']:
        a,z=overall[field].iloc[0],overall[field].iloc[-1]
        row={'指標':field,**{ph:overall.loc[ph,field] for ph in phases},'首末差值':z-a,'相對下降 (%)':100*(a-z)/a if pd.notna(a) and pd.notna(z) and a>0 else np.nan}
        summary.append(row)
    st.dataframe(pd.DataFrame(summary).round(2),hide_index=True,use_container_width=True)
    st.caption('總次數、總停機受期間長短及生產量影響；每次平均停機依原配對算法。')
    label=st.radio('塗層',ANALYSIS_COATS,horizontal=True,key='task2_coat')
    q=eff['Task2_塗層效率']; q=q[q['塗層'].eq(label)].copy()
    st.subheader(label+'｜改善前後實際試塗負荷')
    cols=['改善階段','已知總試塗次數','相關試塗次數','相關再試次數','相關試塗率 (%)']
    st.dataframe(q[cols].round(2),hide_index=True,use_container_width=True)
    phase_metric_chart(st,go,q,phases,'相關試塗次數','相關試塗次數（次）','t2_avg')
    st.subheader('月別實際試塗次數與停機時間')
    c1,c2=st.columns(2)
    scope=c1.radio('月別統計範圍',[MONTHLY_SCOPE_ALL,*ANALYSIS_COATS],horizontal=True,key='t2_month_scope')
    metric=c2.radio('停機統計方式',[DOWNTIME_TOTAL,DOWNTIME_PER_TRIAL],horizontal=True,key='t2_month_downtime_metric')
    show_time_avg=st.checkbox('顯示各階段停機平均線（點線）',value=False,key='t2_month_time_avg')
    combined=eff['Task2_月別試塗與停機']
    order_type='／'.join(g['訂單類型'].dropna().astype(str).unique())
    fig=monthly_combined_fig(go,combined,phases,scope,order_type,metric,show_time_avg)
    if fig is None: st.info('無已知試塗或有效停機紀錄。')
    else:
        st.plotly_chart(fig,use_container_width=True,key='t2_month_combined',config={'displaylogo':False,'toImageButtonOptions':{'format':'png','filename':'月別試塗次數與停機時間','scale':2}})
        trial_s=eff['Task2_階段月均試塗'].set_index(['範圍','改善階段'])
        time_s=eff['Task2_階段月均停機'].set_index(['範圍','改善階段'])
        def shown(v,unit): return f'{v:.2f} {unit}' if pd.notna(v) else '—'
        for phase in phases:
            a=trial_s.loc[(scope,phase)]; t=time_s.loc[(scope,phase)]
            per_trial=metric==DOWNTIME_PER_TRIAL
            tv=t['每次試塗加權平均停機 (min/次)'] if per_trial else t['月均停機分鐘']
            num=int(a['實際試塗次數合計 (N)'])
            st.caption(phase+'｜月均試塗 '+shown(a['每月平均試塗次數'],'次')+f'（N={num}次）｜'+
                       ('每次加權平均停機 ' if per_trial else '月均停機 ')+shown(tv,'min/次' if per_trial else 'min'))
        st.caption('藍柱＝試塗次數（左軸）；橙柱＝停機時間（右軸）。背景區分改善階段。試塗月均為藍色虛線，選用停機平均線為橙色點線。未確認次數或缺漏停機不補0。')
        st.caption(MONTHLY_DOWNTIME_NOTE)
        with st.expander('月別試塗次數與停機明細'):
            st.dataframe(combined[combined['範圍'].eq(scope)].drop(columns='範圍').round(2),hide_index=True,use_container_width=True)
    st.subheader(label+'｜關聯停機時間')
    st.dataframe(q[['改善階段','關聯總停機 (min)','可配對關聯停機 (min)','可配對實際試塗次數','關聯平均停機 (min/次)']].round(2),hide_index=True,use_container_width=True)
    phase_metric_chart(st,go,q,phases,'關聯平均停機 (min/次)','每次關聯平均停機時間','t2_downtime')
    st.caption(EFF_NOTE)
    with st.expander('改善幅度（前期與末期）'):
        change=eff['Task2_改善幅度']; st.dataframe(change[change['塗層'].eq(label)].drop(columns='塗層').round(2),hide_index=True,use_container_width=True)
        st.caption('改善幅度＝（前期－末期）／前期；前期為零或無資料不計。')
    with st.expander('整體實際試塗及停機（不分層、避免重複）'):
        overall=eff['Task2_整體效率']
        st.dataframe(overall.round(2),hide_index=True,use_container_width=True)
        c1,c2=st.columns(2)
        with c1: phase_metric_chart(st,go,overall,phases,'實際已知試塗次數','實際試塗次數（次）','overall_trials')
        with c2: phase_metric_chart(st,go,overall,phases,'平均停機 (min/次)','每次平均停機（min/次）','overall_downtime')
    st.download_button('下載 Task 2 Excel',excel_bytes({**eff,'面漆底漆試塗負荷':all_coats,'整體首末比較':pd.DataFrame(summary)}),'43CP_PVF_Task2_效率分析.xlsx')

def task3_view(st,go,tq,phases,quality):
    st.header('Task 3｜塗層品質改善分析')
    dec=decision_analysis(tq,phases)
    decision_quality_charts(st,go,dec,phases,key_prefix='trial_quality')
    overview=dec['總覽'][dec['總覽']['塗層'].isin(MAIN_COATS)]
    st.subheader('① 品質改善多少？')
    decision_show(st,decision_rate_fig(go,overview,phases,'面漆／底漆｜當次異常NG率改善前後'),'t3_dec_quality')
    st.dataframe(decision_rank(overview,phases).drop(columns=['末期NG次數','首期N','末期N']).round(2),hide_index=True,use_container_width=True)
    decision_show(st,decision_work_fig(go,overview,phases),'t3_dec_work')
    st.caption(DECISION_NOTE)
    st.caption(DECISION_WORK_NOTE)
    with st.expander('首次異常NG率與原始試塗明細指標'):
        decision_show(st,decision_rate_fig(go,overview,phases,'面漆／底漆｜首次當次異常NG率',metric='首次當次異常NG率 (%)',count='首次當次異常NG',denom='首次已知結果'),'t3_dec_first')
        st.dataframe(overview.round(2),hide_index=True,use_container_width=True)
    st.subheader('② 哪些異常仍存在？')
    label=st.radio('塗層',ANALYSIS_COATS,horizontal=True,key='task3_coat')
    raw=dec['異常'][dec['異常']['塗層'].eq(label)]
    # Categories with observed NG are prioritized by post-period rate; related-only
    # purposes remain available in the complete details/Pareto.
    active=raw.groupby('項目')['當次異常NG'].sum() if not raw.empty else pd.Series(dtype=float)
    strict=raw[raw['項目'].isin(active[active.gt(0)].index)]
    st.markdown('**'+decision_findings(strict,phases)+'**')
    decision_show(st,decision_rate_fig(go,strict,phases,label+'｜各異常NG率與差值（優先項目）'),'t3_dec_defects')
    defect_rank=decision_rank(strict,phases)
    st.dataframe(defect_rank.round(2),hide_index=True,use_container_width=True)
    with st.expander('全部異常相關試塗率（含改善目的）與逐次統計'):
        r=tq['異常逐次原始統計']; r=r[r['塗層'].eq(label)]
        if not r.empty:
            st.dataframe(task3_reason_table(r,phases),hide_index=True,use_container_width=True)
        q=quality[quality['塗層'].eq(label)]
        st.dataframe(q.round(2),hide_index=True,use_container_width=True)
    pareto=task3_pareto_view(st,go,tq,phases,label)
    st.subheader('③ 哪些色號需要持續改善？')
    code_label=label
    codes=dec['色號'][dec['色號']['塗層'].eq(code_label)]
    code_detail=dec['色號異常'][dec['色號異常']['塗層'].eq(code_label)]
    if codes.empty: st.info('無可確認的該層塗料代碼；背底漆未提供獨立代碼時不以面漆代碼替代。')
    else:
        if label=='底漆 Primer coat': st.caption('色號比較僅使用已知正面底漆代碼。')
        small_n=int(st.number_input('少樣本提示門檻（色號各期N）',min_value=1,max_value=100,value=DECISION_SAMPLE,step=1,key='t3_codes_n'))
        ranked=decision_rank(codes,phases,small_n)
        # Show codes having post NG before zero records; one-period cases remain visible
        # and explicitly marked as insufficient for improvement judgement.
        st.markdown('**'+decision_findings(codes,phases)+'**')
        decision_show(st,decision_rate_fig(go,codes,phases,code_label+'｜色號NG率改善前後（依末期排序）',small_n=small_n),'t3_dec_codes')
        st.caption('＊為少樣本；— 表示沒有有效分母。排序依末期NG率／次數；低樣本與僅單期色號不得直接判定改善。')
        # For each code show specific post-period actual NG reasons (not retry-only reasons).
        post=code_detail[code_detail['改善階段'].eq(phases[-1])&code_detail['當次異常NG'].gt(0)].sort_values('當次異常NG',ascending=False)
        reasons={c:'；'.join(f"{r['異常項目']}({int(r['當次異常NG'])}次)" for _,r in h.head(3).iterrows()) for c,h in post.groupby('塗料代碼')}
        ranked['末期主要異常']=ranked['項目'].map(reasons).fillna('—')
        st.dataframe(ranked.rename(columns={'項目':'塗料代碼'}).round(2),hide_index=True,use_container_width=True)
        selection=st.selectbox('查詢色號異常明細',['全部代碼']+sorted(codes['項目'].unique()),key='t3_code')
        if selection!='全部代碼':
            detail=code_detail[code_detail['塗料代碼'].eq(selection)].copy()
            detail['項目']=detail['異常項目']
            hit=detail.groupby('項目')['當次異常NG'].sum()
            detail=detail[detail['項目'].isin(hit[hit.gt(0)].index)]
            decision_show(st,decision_rate_fig(go,detail,phases,selection+'｜各異常NG率比較'),'t3_dec_code_detail')
            st.dataframe(decision_rank(detail,phases).round(2),hide_index=True,use_container_width=True)
    st.download_button('下載 Task 3 Excel',excel_bytes({'改善成效總覽':dec['總覽'],'各異常改善比較':dec['異常'],'色號改善比較':dec['色號'],'色號異常明細':dec['色號異常'],'Task3_塗層品質':quality,'Pareto統計':pareto,'異常相關比較':tq['異常逐次比較'],'同代碼相關比較':tq['色號逐次比較'],'逐次處理明細':compact_trial_view(tq['逐次異常明細']),'異常來源':tq['已定位異常來源'],'未定位異常':tq['未定位異常']}),'43CP_PVF_Task3_品質分析.xlsx')

# Production note source: independent unit of analysis (one note / layer / issue).
PROD_LAYERS=[*ANALYSIS_COATS,'層別未確認','其他製程']
P_TOP,P_PRIMER,P_BACK,P_UNKNOWN,P_OTHER=PROD_LAYERS
P_QUALITY='品質異常'; P_SUPPLY='塗料／供料問題'; P_PROCESS='製程／素材問題'
P_RULES=[
('膜厚不足',P_QUALITY,r'膜厚(?:(?!實測|漆盤)[^,;()]){0,9}?(?:不足(?!漆盤)|過低|偏低)|(?:不足|過低)膜厚'),
('膜厚過高',P_QUALITY,r'膜厚.{0,9}?(?:過高|偏高|超上限|超過上限)|無法再降低膜厚'),
('膜厚問題（方向未記錄）',P_QUALITY,r'膜厚問題'),
('色差異常',P_QUALITY,r'色差.{0,16}?(?:過大|不符|超過|超標|超規|異常|NG)|偏色'),
('光澤異常',P_QUALITY,r'光澤.{0,10}?(?:不足|過低|過高|超過|超標|不符|異常|NG)'),
('髮絲紋',P_QUALITY,r'髮絲紋(?:路)?'),
('表面樣態不佳',P_QUALITY,r'表面(?:品質)?(?:樣態|狀態|品質).{0,8}?(?:不佳|不良|不均|異常|與前批次不同|NG)|表面不良'),
('游痕',P_QUALITY,r'[游遊]痕'),
('水痕',P_QUALITY,r'水痕'),
('龜裂／漆裂',P_QUALITY,r'龜裂|漆裂|塗膜裂'),
('顆粒／粒狀',P_QUALITY,r'(?<!合金)顆粒|油漆粒狀|漆粒'),
('片狀漆屑',P_QUALITY,r'片狀漆屑'),
('污染',P_QUALITY,r'污染'),
('浮色',P_QUALITY,r'浮色'),
('塗裝輥痕',P_QUALITY,r'塗裝輥痕'),
('MEK耐溶劑異常',P_QUALITY,r'MEK.{0,18}?(?:NG|試驗差|不符|不足|見底漆|脫漆)'),
('鉛筆硬度不足',P_QUALITY,r'鉛筆硬度.{0,16}?(?:不足|NG|不符)'),
('氣泡',P_QUALITY,r'氣泡|起泡'),
('火山孔',P_QUALITY,r'火山孔|針孔'),
('附著性異常',P_QUALITY,r'附著(?:性|力).{0,8}?(?:不佳|NG|不足|不良)|剝離'),
('油漆不足',P_SUPPLY,r'油漆不足|塗料不足'),
('油漆過期',P_SUPPLY,r'(?:油漆|舊批號|批號).{0,55}?過期|過期油漆'),
('油漆結塊',P_SUPPLY,r'結塊'),
('流動性不佳',P_SUPPLY,r'流動性不佳|流動性不足'),
('黏度異常',P_SUPPLY,r'[黏粘]度.{0,10}?(?:異常|過高|過低|不足)'),
('底漆問題（項目未記錄）',P_QUALITY,r'底漆(?:PNBP[A-Z0-9]{5})?因素'),
('漆盤溢出',P_PROCESS,r'漆盤.{0,15}?溢出'),
('塗向設定不符',P_PROCESS,r'塗向修改|順塗不符'),
('素材／上製程夾痕',P_PROCESS,r'上製程缺陷.{0,25}?夾痕'),
('合金粒印痕',P_PROCESS,r'合金粒印痕'),
('板形異常',P_PROCESS,r'中央波狀|出口檢出邊波'),
]
P_CODE=re.compile(r'PNB[A-Z0-9]{6}(?![A-Z0-9])',re.I)
P_LAYER_MARK=re.compile(r'背底漆|背面底漆|正面底漆|正底漆|面底漆|面底油漆|面底|底漆|PNBP[A-Z0-9]{5}|正面漆|面漆|PNBCE[A-Z0-9]{4}|背面|正面',re.I)
P_TRIAL=re.compile(r'試塗(?:結果|第|[一二三四五六七八九十0-9]+次)|連續試塗|本次試塗|第[一二三四五六七八九十0-9]+次\(試塗')
P_COLS=['備註編號','Excel列號','生產日期','塗層','異常項目','問題類別','紀錄範圍','處置','判定依據','塗料代碼','證據','原始備註']

def read_production_notes(data):
    with pd.ExcelFile(io.BytesIO(data)) as book:
        candidates=[]
        for sheet in book.sheet_names:
            head=book.parse(sheet,nrows=0)
            cols={norm(c).lower():c for c in head.columns}
            if {'time','note'}.issubset(cols):
                d=book.parse(sheet)
                candidates.append((len(d),sheet,d[[cols['time'],cols['note']]].set_axis(['Time','Note'],axis=1)))
        if not candidates: raise ValueError('找不到 Time、Note 欄位；請確認生產備註Excel格式。')
        _,sheet,d=max(candidates,key=lambda x:x[0])
    return sheet,d

def production_layer(line,start,end,reason,note,codes):
    # Explicit causal attribution outranks a general header or a surface location.
    if reason in ['素材／上製程夾痕','合金粒印痕','板形異常']: return P_OTHER,'素材／上製程或板形紀錄'
    masked=re.sub(r'(?:未見|無見|沒有露出|未露出)底漆','　　　',line)
    near=masked[max(0,start-90):min(len(line),end+55)]
    primer_token=r'(背面底漆|背底漆|正面底漆|正底漆|面底漆|底漆)'
    explicit=re.search(primer_token+r'[^,;。()]{0,24}造成',near)
    adjust=re.search(primer_token+r'請添加稀釋劑',note)
    if reason in ['髮絲紋','表面樣態不佳'] and explicit:
        return (P_BACK if explicit.group(1).startswith('背') else P_PRIMER),'備註明示底漆造成'
    if reason in ['髮絲紋','表面樣態不佳'] and adjust:
        return (P_BACK if adjust.group(1).startswith('背') else P_PRIMER),'同筆備註指定底漆調整（處置關聯，非根因驗證）'
    # Match a coat marker nearest BEFORE issue, confined to its clause where possible.
    prev=masked[:start]; clause=re.split(r'[,;。]',prev)[-1]
    markers=list(P_LAYER_MARK.finditer(clause))
    if not markers:
        # Back-side context carries forward in the same line for MEK / colour etc.
        if reason in ['MEK耐溶劑異常','鉛筆硬度不足','油漆不足','油漆過期','漆盤溢出']:
            markers=list(P_LAYER_MARK.finditer(prev))
    # Some material names appear after the problem (油漆不足(PNBP...)).
    tail=masked[end:end+30]
    post=re.match(r'\s*\(?\s*(PNBP[A-Z0-9]{5}|PNBCE[A-Z0-9]{4})',tail,re.I)
    if markers and markers[-1].group() in ('背底漆','背面底漆'): token=markers[-1].group()
    elif post: token=post.group(1).upper()
    elif markers: token=markers[-1].group().upper()
    else: token=''
    if reason=='底漆問題（項目未記錄）':
        return (P_BACK if token in ('背底漆','背面底漆') or re.search(r'背(?:面)?$',masked[max(0,start-2):start]) else P_PRIMER),'明示底漆因素，未註明缺陷項目'
    if reason=='塗向設定不符' and ('正底漆' in line or 'PNBP' in line): return P_PRIMER,'同句正底漆塗向設定'
    if reason=='污染' and (not token or token.startswith('PNBCE')): return P_UNKNOWN,'污染未明示塗層'
    if reason in ['片狀漆屑','龜裂／漆裂'] and '側' in line and '正面' not in line: return P_UNKNOWN,'側牆／側面，未明示塗層'
    if token in ('背底漆','背面底漆'): return P_BACK,'鄰近背面底漆名稱'
    if token.startswith('PNBP') or '底' in token: return P_PRIMER,'鄰近正面底漆名稱／代碼'
    if token=='背面': return P_UNKNOWN,'僅記背面，未註明底漆或背面漆'
    if token: return P_TOP,'鄰近正面／面漆名稱或代碼'
    if reason=='污染': return P_UNKNOWN,'污染未明示塗層'
    if reason in ['片狀漆屑','龜裂／漆裂'] and '側' in line and '正面' not in line:
        return P_UNKNOWN,'側牆／側面，未明示塗層'
    if reason=='顆粒／粒狀' and '面底油漆' in line: return P_PRIMER,'明示面底油漆'
    top=any(c.startswith('PNBCE') for c in codes); primer=any(c.startswith('PNBP') for c in codes)
    if top and not primer: return P_TOP,'同筆面漆代碼（推定）'
    if primer and not top: return P_PRIMER,'同筆底漆代碼（推定）'
    return P_UNKNOWN,'備註未明示塗層'

def production_notes_extract(df):
    out=[]; audit=[]
    for i,r in df.reset_index(drop=True).iterrows():
        date=parse_date(r['Time']); raw='' if pd.isna(r['Note']) else str(r['Note']); note=norm(raw)
        if not note and pd.isna(date): continue
        rid=f'P{i+2:06d}'; codes=list(dict.fromkeys(c.upper() for c in P_CODE.findall(note)))
        hits=[]; skipped=[]
        for line in re.split(r'\n+|。|;',note):
            line=line.strip()
            if not line: continue
            scope='明示試塗' if P_TRIAL.search(line) else '生產備註'
            # Trial conditions used to PRODUCE do not make a later observation trial-only.
            if '試塗條件生產' in line: scope='生產備註'
            if '與試塗合計' in line: scope='生產備註'
            if '本次試塗' in note and '髮絲紋' in line and not re.search(r'生產時|生產後',line): scope='明示試塗'
            if '底漆' in line and '因素' in line and re.search(r'因試塗[0-9一二三四五]+次',note): scope='明示試塗'
            matches=[]
            for reason,kind,pat in P_RULES:
                for m in re.finditer(pat,line,re.I): matches.append((reason,kind,m.start(),m.end()))
            # Actual MEK result below the stated standard, including variants of 量測.
            for m in re.finditer(r'MEK標準\s*(\d+)下.{0,18}?實際[^0-9]{0,8}(\d+)下',line,re.I):
                if int(m[2])<int(m[1]): matches.append(('MEK耐溶劑異常',P_QUALITY,m.start(),m.end()))
            for reason,kind,start,end in matches:
                # Explicit OK alone is a passing inspection, not a defect occurrence.
                if re.match(r'\s*OK\b',line[end:],re.I) and not re.search(r'出現|明顯|不佳|不均|輕微|有手感',line[max(0,start-20):end]):
                    skipped.append(reason+'：OK'); continue
                if reason=='浮色' and re.search(r'57B373P10',line) and 'PNBCE' not in line:
                    skipped.append('非PVF色號浮色'); continue
                # A specifically named surface symptom supersedes generic surface wording in the same line.
                if reason=='表面樣態不佳' and any(k in line for k in ['髮絲紋','游痕','龜裂','漆裂','水痕','油漆粒狀']): continue
                layer,basis=production_layer(line,start,end,reason,note,codes)
                if reason=='膜厚過高' and '面底漆膜厚實測' in line: layer,basis=P_PRIMER,'實測底漆膜厚與無法再降低膜厚'
                if reason=='膜厚過高' and '生產膜厚' in line: scope='生產備註'
                # Mere process reference to a trial must not change a production observation.
                if reason=='板形異常' and '入口素材' in line: layer=P_OTHER
                disposition='未記錄'
                if re.search(r'退料|退塗|不投產|暫緩投產|暫不投產',line): disposition='退料／退塗／暫緩'
                elif re.search(r'暫留|待判|品質疑慮',line): disposition='暫留／待判'
                elif re.search(r'同意|一級放行|確認OK|可生產|可繼續投產',line,re.I): disposition='允收／放行'
                hits.append(dict(zip(P_COLS,[rid,i+2,date,layer,reason,kind,scope,disposition,basis,' / '.join(codes),line,raw])))
        # Evidence in the same note can resolve repeated symptom mentions.
        for h in hits:
            if h['塗層']!=P_UNKNOWN or '背面' in h['判定依據'] or '側牆' in h['判定依據']: continue
            known={x['塗層'] for x in hits if x['異常項目']==h['異常項目'] and x['塗層'] in [P_TOP,P_PRIMER,P_BACK]}
            if len(known)==1: h['塗層']=next(iter(known)); h['判定依據']='同筆重複異常之明確塗層'
        # Repeated inferred topcoat in a note with explicit causal primer is the same defect, not a second.
        for h in hits:
            explicit=[x for x in hits if x['異常項目']==h['異常項目'] and '明示底漆造成' in x['判定依據']]
            explicit_layers={x['塗層'] for x in explicit if x['塗層'] in (P_PRIMER,P_BACK)}
            if len(explicit_layers)==1 and h['塗層']==P_TOP and '明示' not in h['判定依據']:
                h['塗層']=next(iter(explicit_layers)); h['判定依據']='同筆備註明示底漆造成'
        uniq={}
        for h in hits:
            k=(h['塗層'],h['異常項目'])
            if k not in uniq or (uniq[k]['紀錄範圍']=='明示試塗' and h['紀錄範圍']=='生產備註'):
                uniq[k]=h
        # If specific thickness issue and generic thickness appear, keep only the specific one on same layer.
        for k in list(uniq):
            if k[1]=='膜厚問題（方向未記錄）' and any((k[0],a) in uniq for a in ['膜厚不足','膜厚過高']): del uniq[k]
        out.extend(uniq.values())
        audit.append({'備註編號':rid,'Excel列號':i+2,'生產日期':date,'塗料代碼':' / '.join(codes),'異常摘要':'；'.join(h['塗層']+'｜'+h['異常項目'] for h in uniq.values()),'核對狀態':'已擷取' if uniq else '未辨識異常／請核對','排除／確認說明':'；'.join(dict.fromkeys(skipped)),'原始備註':raw})
    ad=pd.DataFrame(audit,columns=['備註編號','Excel列號','生產日期','塗料代碼','異常摘要','核對狀態','排除／確認說明','原始備註'])
    ad['疑似重複']=ad.duplicated(['生產日期','原始備註'],keep=False)
    return ad,pd.DataFrame(out,columns=P_COLS)

def production_pareto(data,phases):
    out=[]; cols=['塗層','改善階段','異常項目','次數','占比 (%)','累積占比 (%)']
    for (layer,phase),h in data.groupby(['塗層','改善階段']):
        t=h.drop_duplicates(['備註編號','塗層','異常項目']).groupby('異常項目').size().rename('次數').reset_index().sort_values(['次數','異常項目'],ascending=[False,True])
        if t.empty: continue
        total=t['次數'].sum(); t['占比 (%)']=100*t['次數']/total; t['累積占比 (%)']=100*t['次數'].cumsum()/total; t['塗層']=layer; t['改善階段']=phase
        out.append(t[cols])
    return pd.concat(out,ignore_index=True) if out else pd.DataFrame(columns=cols)

def production_view(st,go,upload,task1,fileid):
    @st.cache_data(show_spinner=False)
    def load_prod(raw,version):
        sheet,d=read_production_notes(raw); a,h=production_notes_extract(d); return sheet,a,h
    try: sheet,a,h=load_prod(upload.getvalue(),APP_VERSION)
    except Exception as ex: st.error(f'生產備註讀取失敗：{ex}'); return
    st.sidebar.caption('生產備註工作表：'+sheet+'｜專用PVF資料')
    st.caption('資料來源：Production note（Time、Note）。視為43CP PVF專用來源，每列為一筆備註；無訂單／鋼捲唯一識別及生產量。自動分類請於Task 1核對。')
    if task1:
        st.header('Task 1｜生產備註核對')
        st.caption('同筆同塗層同異常只保留一次；不同異常分列。請核對原始備註與判定依據，層別不明不強制歸類。')
        st.dataframe(a.drop(columns=['疑似重複']),hide_index=True,use_container_width=True,column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')})
        st.subheader('異常分類明細')
        st.dataframe(h.drop(columns=['原始備註']),hide_index=True,use_container_width=True,column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')})
        if a['疑似重複'].any(): st.warning('存在日期及內容完全相同的備註；仍保留各列，請確認是否重複輸入。')
        st.download_button('下載生產備註核對 Excel',excel_bytes({'原始備註核對':a,'異常分類明細':h}),'PVF_生產備註核對.xlsx')
        return
    st.header('Task 3｜生產異常改善分析')
    st.info('改善成效圖表需要各期已知試塗結果分母。請將「資料來源」切換為「試塗資料」或「試塗＋生產綜合」；本頁保留生產異常項次分析。')
    valid=a['生產日期'].dropna()
    if valid.empty: st.warning('生產備註無有效日期。'); return
    with st.sidebar:
        st.header('分析條件')
        mode=st.radio('改善階段',['兩階段','三階段'],horizontal=True,key='task1_phase_mode')
        phases=[A,B] if mode=='兩階段' else [A,'第一階段改善後','第二階段改善後']
        defaults=default_phase_windows(valid.min().date(),valid.max().date(),mode); windows=[]
        for i,(phase,w) in enumerate(zip(phases,defaults)):
            st.markdown('**'+phase+'**'); c1,c2=st.columns(2)
            start=c1.text_input('開始日期',w[0].strftime('%Y/%m/%d'),key=f't1_start_{fileid}_{mode}_{i}')
            end=c2.text_input('結束日期',w[1].strftime('%Y/%m/%d'),key=f't1_end_{fileid}_{mode}_{i}')
            try: windows.append((manual_date(start),manual_date(end)))
            except (ValueError,OverflowError): windows.append((None,None))
    if not all(w[0] and w[1] and w[0]<=w[1] for w in windows) or not all(windows[i][1]<windows[i+1][0] for i in range(len(windows)-1)):
        st.error('請輸入正確日期，各改善期間不得重疊。'); return
    st.caption('；'.join(f'{p}：{x:%Y/%m/%d}–{y:%Y/%m/%d}' for p,(x,y) in zip(phases,windows)))
    c1,c2=st.columns(2)
    layer=c1.radio('塗層',PROD_LAYERS,horizontal=True,key='prod_layer')
    kind=c2.radio('異常類別',[P_QUALITY,P_SUPPLY,P_PROCESS,'全部問題'],horizontal=True,key='prod_kind')
    include_trial=st.checkbox('納入備註內明示試塗紀錄（可能與試塗資料重複）',value=False,key='prod_include_trial')
    h=h.copy(); a=a.copy()
    for d in [h,a]:
        d['改善階段']='未選期間'
        for phase,(start,end) in zip(phases,windows): d.loc[d['生產日期'].between(pd.Timestamp(start),pd.Timestamp(end)),'改善階段']=phase
    h=h[h['改善階段'].isin(phases)]; a=a[a['改善階段'].isin(phases)]
    if not include_trial: h=h[h['紀錄範圍'].ne('明示試塗')]
    if kind!='全部問題': h=h[h['問題類別'].eq(kind)]
    h=h[h['塗層'].eq(layer)]
    p=production_pareto(h,phases)
    st.caption('統計單位：備註 × 塗層 × 異常項目（項次）。占比為各異常項次占比，非生產不良率；同一筆可有多種異常。無法依訂單類型或PASS篩選。')
    summary=[]
    for phase in phases:
        n=h[h['改善階段'].eq(phase)]
        summary.append({'改善階段':phase,'來源備註數':int(a['改善階段'].eq(phase).sum()),'相關異常備註數':n['備註編號'].nunique(),'異常項次':len(n)})
    st.dataframe(pd.DataFrame(summary),hide_index=True,use_container_width=True)
    period=st.radio('顯示階段',['全部階段',*phases],horizontal=True,key='prod_period')
    for phase in phases if period=='全部階段' else [period]:
        g=p[p['改善階段'].eq(phase)]
        fig=coating_pareto_fig(go,g,layer,phase,'生產備註項次')
        if fig is None: st.info(phase+'：無符合條件的異常紀錄。')
        else:
            fig.update_layout(title_text=f'{layer}｜{phase}｜生產異常 Pareto（{int(g["次數"].sum())} 項次）')
            st.plotly_chart(fig,use_container_width=True,key='prod_chart_'+phase,config={'displaylogo':False,'toImageButtonOptions':{'format':'png','scale':2,'filename':layer+'_'+phase+'_生產Pareto'}})
    if not p.empty:
        st.subheader('改善前後｜各異常項次比較')
        compare=p.pivot(index='異常項目',columns='改善階段',values='次數').reindex(columns=phases).fillna(0).astype(int).reset_index()
        st.dataframe(compare,hide_index=True,use_container_width=True)
    st.caption('各階段紀錄時間及生產量可能不同，原始項次差異不能直接解讀為品質改善率。')
    with st.expander('異常來源與統計明細'):
        st.dataframe(p.round(2),hide_index=True,use_container_width=True)
        st.dataframe(h,hide_index=True,use_container_width=True,column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')} if DATE in h.columns else None)
    st.download_button('下載生產異常分析 Excel',excel_bytes({'生產統計':pd.DataFrame(summary),'Pareto':p,'異常明細':h,'來源備註':a}),'PVF_生產異常分析.xlsx')



# A common ledger for the two stages: one stage + record/attempt + coat + defect.
# Preserve stage identity and the original category for audit; no date-only matching.
COMBINED_SOURCES=['試塗','生產']
COMBINED_MODES=['異常相關次數（含改善試塗）','僅當次有異常依據']
COMBINED_COLS=['來源','紀錄識別','生產日期','改善階段','塗層','異常項目','原始異常項目','問題類別','試塗結果','原始列號','判定依據','證據']
COMMON_CATEGORY={
    '膜厚問題（方向未記錄）':'膜厚異常（方向未註明）',
    '光澤異常':'光澤異常（方向未註明）',
    '顆粒／粒狀':'顆粒感','龜裂／漆裂':'龜裂／漆裂','龜裂':'龜裂／漆裂',
    '塗裝輥痕':'輥痕','鉛筆硬度不足':'鉛筆硬度異常',
    '黏度異常':'黏度異常（方向未註明）',
    '底漆問題（項目未記錄）':'塗料異常（項目未註明）',
}
def common_category(reason,evidence=''):
    if reason in ['光澤異常','黏度異常']:
        prefix='光澤' if reason=='光澤異常' else '[黏粘]度'
        if re.search(prefix+r'[^,;。]{0,10}?(?:不足|過低|偏低)',norm(evidence)):
            return '光澤不足' if reason=='光澤異常' else '黏度過低'
        if re.search(prefix+r'[^,;。]{0,10}?(?:過高|偏高|超過|超標)',norm(evidence)):
            return '光澤過高' if reason=='光澤異常' else '黏度過高'
    return COMMON_CATEGORY.get(reason,reason)

def combined_occurrences(tq,production,phases,windows,mode=COMBINED_MODES[0]):
    base=tq['逐次異常明細']
    f=tq['已定位異常來源'].copy()
    if mode==COMBINED_MODES[1]:
        # Purpose / accepted correction alone is not a demonstrated new defect.
        # THICKNESS_CHAIN_RULE still has same-attempt thickness evidence.
        f=f[~f['層別判定'].isin([IMPROVEMENT_RULE,FINAL_REASON_RULE,OK_ADJUST_RULE])]
    b=base[TRIAL_KEY+[DATE,'試塗結果']].drop_duplicates(TRIAL_KEY)
    f=f.drop(columns=['試塗結果',DATE],errors='ignore').merge(b,on=TRIAL_KEY,how='inner',validate='many_to_one')
    rows=[]
    for _,r in f.iterrows():
        lay=r['異常塗層']; layer=P_TOP if lay=='面漆' else P_PRIMER if lay=='底漆' else P_BACK if lay=='背底漆' else P_OTHER if lay=='製程因素' else P_UNKNOWN
        orig=r['異常內容']
        kind=P_PROCESS if orig in PROCESS_FAULTS else P_SUPPLY if orig.startswith(('黏度','流動性')) or orig in ('油漆不足','油漆過期','油漆結塊') else P_QUALITY
        rows.append(dict(zip(COMBINED_COLS,['試塗',f"{r['事件編號']}/第{int(r['試塗序次'])}次",r[DATE],r['改善階段'],layer,common_category(orig,r.get('判定依據','')),orig,kind,r['試塗結果'],r.get('原始列號',''),r.get('層別判定',''),r.get('判定依據','')])))
    for _,r in production[production['紀錄範圍'].eq('生產備註')].iterrows():
        orig=r['異常項目']
        rows.append(dict(zip(COMBINED_COLS,['生產',r['備註編號'],r[DATE],'未選期間',r['塗層'],common_category(orig,r['證據']),orig,r['問題類別'],'不適用',r['Excel列號'],r['判定依據'],r['證據']])))
    out=pd.DataFrame(rows,columns=COMBINED_COLS)
    out[DATE]=pd.to_datetime(out[DATE],errors='coerce')
    # Reassign both from exactly the same phase windows.
    out['改善階段']='未選期間'
    for phase,(start,end) in zip(phases,windows):
        out.loc[out[DATE].between(pd.Timestamp(start),pd.Timestamp(end)),'改善階段']=phase
    out=out[out['改善階段'].isin(phases)]
    # Front and back primer are distinct layers, each counted once per item and attempt.
    return out.drop_duplicates(['來源','紀錄識別','塗層','異常項目']).reset_index(drop=True)

def combined_pareto(data):
    cols=['塗層','改善階段','異常項目','試塗次數','生產次數','次數','占比 (%)','累積占比 (%)']
    rows=[]
    for (layer,phase),g in data.groupby(['塗層','改善階段']):
        t=g.groupby(['異常項目','來源']).size().unstack(fill_value=0).reindex(columns=COMBINED_SOURCES,fill_value=0).reset_index()
        t=t.rename(columns={'試塗':'試塗次數','生產':'生產次數'}); t['次數']=t['試塗次數']+t['生產次數']
        t=t.sort_values(['次數','異常項目'],ascending=[False,True]).reset_index(drop=True)
        total=t['次數'].sum(); t['占比 (%)']=100*t['次數']/total; t['累積占比 (%)']=100*t['次數'].cumsum()/total
        t['塗層']=layer; t['改善階段']=phase; rows.append(t[cols])
    return pd.concat(rows,ignore_index=True) if rows else pd.DataFrame(columns=cols)

def combined_pareto_fig(go,g,layer,phase):
    fig=coating_pareto_fig(go,g,layer,phase,'試塗＋生產')
    if fig is None: return None
    n=int(g['次數'].sum()); names=g['異常項目'].tolist()
    fig.data[0].y=(100*g['試塗次數']/n).tolist()
    fig.data[0].customdata=g['試塗次數'].tolist()
    fig.data[0].name='試塗'; fig.data[0].marker.color='#397fbe'
    fig.data[0].hovertemplate='%{x}<br>試塗：%{customdata}次（%{y:.2f}%）<extra></extra>'
    fig.add_bar(x=names,y=(100*g['生產次數']/n).tolist(),name='生產',marker_color='#32978c',width=.62,customdata=g['生產次數'].tolist(),hovertemplate='%{x}<br>生產：%{customdata}次（%{y:.2f}%）<extra></extra>')
    fig.data=(fig.data[0],fig.data[2],fig.data[1])
    fig.update_layout(barmode='stack',title_text=f'{layer}｜{phase}｜試塗＋生產 Pareto（{n} 項次）',
        height=fig.layout.height+45,margin=dict(t=110),legend=dict(orientation='h',x=.5,xanchor='center',y=1.09,yanchor='bottom',traceorder='normal',borderwidth=0,bgcolor='rgba(255,255,255,0)'))
    return fig

def combined_view(st,go,tq,production,audit,phases,windows):
    st.header('Task 3｜試塗＋生產異常綜合分析')
    st.caption('底漆 Primer coat 即正面底漆，背面底漆分開；43CP PVF 全部訂單類型；生產備註無完整訂單／PASS欄位，因此綜合分析不套用試塗訂單、PASS或色號篩選。各階段日期一致。')
    if not tq['逐次異常明細'].empty:
        decision_quality_charts(st,go,decision_analysis(tq,phases),phases,key_prefix='combined_quality',combined=True)
    else:
        st.subheader('改善成效｜異常率比較')
        for title in ['改善前後異常率對比圖','各異常項目改善成效（%）']:
            st.markdown('#### '+title)
            st.info('選定期間無試塗紀錄。生產備註無有效NG率分母，無法繪製此圖。')
    st.divider()
    st.subheader('原試塗＋生產異常綜合分析')
    c1,c2=st.columns(2)
    layer=c1.radio('塗層',PROD_LAYERS,horizontal=True,key='combined_layer')
    kind=c2.radio('問題類別',[P_QUALITY,P_SUPPLY,P_PROCESS,'全部問題'],horizontal=True,key='combined_kind')
    mode=st.radio('試塗計數方式',COMBINED_MODES,horizontal=True,key='combined_mode',help='含改善試塗：依既有Task 3規則，包含延續改善及最終OK的處理目的；僅當次有異常依據：排除只有前次原因或OK調整目的的試塗。')
    all_rows=combined_occurrences(tq,production,phases,windows,mode)
    rows=all_rows[all_rows['塗層'].eq(layer)]
    if kind!='全部問題': rows=rows[rows['問題類別'].eq(kind)]
    p=combined_pareto(rows)
    s=[]
    for phase in phases:
        h=rows[rows['改善階段'].eq(phase)]
        trial=int(h['來源'].eq('試塗').sum()); prod=int(h['來源'].eq('生產').sum())
        s.append({'改善階段':phase,'試塗異常項次':trial,'生產異常項次':prod,'合計項次':trial+prod})
    summary=pd.DataFrame(s)
    decision_show(st,combined_source_fig(go,p,phases,layer),'combined_source_overview')
    st.dataframe(summary,hide_index=True,use_container_width=True)
    st.caption('上述記錄量僅供核對資料與處理負荷，不代表品質改善；各期試塗次數及產量可能不同。')
    st.caption('一次試塗／一筆生產備註，同塗層同異常只計1次。若同一次有兩個不同異常，則計2項次。試塗與生產各自發生時均計入；生產備註內明示試塗的紀錄不重複計入。')
    if mode==COMBINED_MODES[0]: st.caption('包含為前次異常而進行的改善試塗（含OK），代表異常相關處理負荷，並非每次均實際NG。')
    period=st.radio('顯示階段',['全部階段',*phases],horizontal=True,key='combined_period')
    for phase in phases if period=='全部階段' else [period]:
        h=p[p['改善階段'].eq(phase)]
        fig=combined_pareto_fig(go,h,layer,phase)
        if fig is None: st.info(phase+'：無符合條件異常紀錄。')
        else: st.plotly_chart(fig,use_container_width=True,key='combined_pareto_'+phase,config={'displaylogo':False,'toImageButtonOptions':{'format':'png','scale':2,'filename':layer+'_'+phase+'_綜合Pareto'}})
    if not p.empty:
        with st.expander('各異常原始項次（供核對，不代表改善成效）'):
            t=p.pivot(index='異常項目',columns='改善階段',values=['試塗次數','生產次數','次數'])
            t=t.reindex(columns=pd.MultiIndex.from_product([['試塗次數','生產次數','次數'],phases])).fillna(0).astype(int)
            t=t.reindex(columns=pd.MultiIndex.from_tuples([(k,ph) for ph in phases for k in ['試塗次數','生產次數','次數']]))
            t.columns=[f'{ph}｜'+('合計' if k=='次數' else k) for k,ph in t.columns]
            st.dataframe(t.reset_index(),hide_index=True,use_container_width=True)
            st.caption('各期試塗次數與產量不同，不以原始項次增減判定品質改善。')
    st.caption('Pareto分母＝選定塗層及階段之異常項次合計，非生產不良率。生產備註缺少唯一鋼捲／訂單識別，無法保證所有跨檔重複均已排除；同日同類但不同實際紀錄不自動合併。')
    excluded=production[production['紀錄範圍'].eq('明示試塗')]
    with st.expander('來源核對／明示試塗排除紀錄'):
        st.dataframe(rows,hide_index=True,use_container_width=True,column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')} if DATE in rows.columns else None)
        st.caption('生產備註內明示試塗者（不納入綜合統計）')
        st.dataframe(excluded,hide_index=True,use_container_width=True,column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')} if DATE in excluded.columns else None)
    st.download_button('下載綜合 Pareto Excel',excel_bytes({'綜合統計':summary,'Pareto':p,'選定異常明細':rows,'全部塗層異常明細':all_rows,'明示試塗排除':excluded,'生產備註核對':audit}),'43CP_PVF_試塗及生產綜合Pareto.xlsx')



# PPT-only rendering helpers. Reuse application chart data but adapt the
# canvas, type size and page density to a 16:9 presentation.
PPT_CHART_WIDTH=1200
PPT_CHART_HEIGHT=560
PPT_CHART_SCALE=4

def ppt_normal_scope(g,tq):
    """Never trust upstream selection or reuse a cross-order summary."""
    sub=g[g['訂單類型'].eq(NORMAL)].copy()
    ids=set(sub['事件編號'])
    return sub,{k:tq[k][tq[k]['事件編號'].isin(ids)].copy()
                for k in ['逐次異常明細','已定位異常來源']}

def ppt_metric_value(v,unit):
    if pd.isna(v): return '—'
    return (f'{float(v):,.0f}' if unit=='次' else f'{float(v):,.2f}')+unit

def ppt_relative_change(a,b):
    if pd.isna(a) or pd.isna(b) or a<=0: return '—'
    return f'{(b-a)/a*100:+.2f}%'

def ppt_metric_table(frame,phases,metrics):
    """All comparison cells explicitly carry their metric unit. Change is always relative %."""
    rows=[]
    h=frame.set_index('改善階段').reindex(phases)
    for title,col,unit in metrics:
        vs=pd.to_numeric(h[col],errors='coerce').tolist()
        rows.append({'指標':title,**{ph:ppt_metric_value(v,unit) for ph,v in zip(phases,vs)},
                     '相對變化 (%)':ppt_relative_change(vs[0],vs[-1])})
    return pd.DataFrame(rows,columns=['指標',*phases,'相對變化 (%)'])

def ppt_overview_table(over,dec,phases):
    """Single executive summary. Pairing rows are only needed when coverage differs."""
    h=over.set_index('改善階段').reindex(phases)
    def different(a,b):
        x=pd.to_numeric(h[a],errors='coerce')
        y=pd.to_numeric(h[b],errors='coerce')
        return bool((~(x.eq(y)|(x.isna()&y.isna()))).any())
    metrics=[('實際試塗次數（樣本量）','實際已知試塗次數','次')]
    if different('實際已知試塗次數','可配對實際試塗次數'):
        metrics.append(('可配對試塗次數','可配對實際試塗次數','次'))
    metrics.append(('總停機時間','總停機 (min)',' min'))
    if different('總停機 (min)','可配對停機 (min)'):
        metrics.append(('可配對停機時間','可配對停機 (min)',' min'))
    metrics.append(('每次平均停機時間','平均停機 (min/次)',' min/次'))
    summary=[ppt_metric_table(over,phases,metrics)]
    # Keep the strictly comparable NG rate and k/N together, rather than
    # repeating the rate and denominator on a second slide.
    for coat in MAIN_COATS:
        t=dec['總覽'][dec['總覽']['塗層'].eq(coat)]
        row=ppt_metric_table(t,phases,[(coat+' NG率','當次異常NG率 (%)','%')])
        z=t.set_index('改善階段').reindex(phases)
        for ph in phases:
            k=z.at[ph,'當次異常NG']; n=z.at[ph,'結果已知']
            if pd.notna(k) and pd.notna(n) and n>0:
                row.loc[0,ph]=f"{row.loc[0,ph]} ({int(k)}/{int(n)})"
        summary.append(row)
    return pd.concat(summary,ignore_index=True)

def ppt_defect_comparison_fig(go,strict,phases,coat,data=None,suffix=''):
    """One PPT-only exhibit: before/after rate, relative improvement and new issues."""
    if data is None: data,_=decision_relative_data(strict,phases)
    if data.empty: return None
    data=decision_compare_order(data,'dumbbell').reset_index(drop=True)
    fig=decision_dumbbell_fig(go,strict,phases,coat,data=data,suffix=suffix)
    if fig is None: return None
    # Preserve the original marker and connecting-line encodings; only
    # rearrange the value columns to fit the improvement/status column.
    fig.layout.xaxis.domain=[0,.49]
    fig.layout.xaxis2.domain=[.51,1]
    for tr in fig.data:
        if tr.xaxis=='x2' and tr.mode=='text':
            v=float(tr.x[0]) if len(tr.x) else .25
            tr.x=[.17 if v<.5 else .48]*len(tr.x)
    for ann in fig.layout.annotations:
        if ann.xref=='x2':
            ann.x=.17 if float(ann.x)<.5 else .48
    fig.add_annotation(x=.82,y=1.025,xref='x2',yref='paper',text='<b>改善幅度</b><br>（相對 %）',
        xanchor='center',yanchor='bottom',showarrow=False,align='center',
        font=dict(size=12,color='#203344'))
    for direction,color in [('改善','#27876c'),('惡化','#c65c4b'),('新增異常','#c65c4b'),('無變化','#64748b')]:
        h=data[data['方向'].eq(direction)]
        if h.empty: continue
        labels=[f"{direction} {abs(v):.2f}%" if direction in ('改善','惡化') else direction
                for v in h['改善成效 (%)']]
        fig.add_scatter(x=[.82]*len(h),y=h.index.tolist(),xaxis='x2',mode='text',showlegend=False,
            text=labels,textposition='middle center',textfont=dict(size=13,color=color),
            hovertext=[decision_compare_hover(r,phases) for _,r in h.iterrows()],
            hovertemplate='%{hovertext}<extra></extra>')
    return fig

def ppt_defect_comparison_pages(go,strict,phases,coat,page_size=10):
    data,_=decision_relative_data(strict,phases)
    if data.empty: return
    data=decision_compare_order(data,'dumbbell').reset_index(drop=True)
    full=ppt_defect_comparison_fig(go,strict,phases,coat,data=data)
    n=len(data); pages=int(np.ceil(n/page_size))
    for j in range(pages):
        suffix=f'（{j+1}/{pages}）' if pages>1 else ''
        fig=ppt_defect_comparison_fig(go,strict,phases,coat,data=data.iloc[j*page_size:(j+1)*page_size],suffix=suffix)
        fig.layout.xaxis.range=full.layout.xaxis.range
        fig.layout.xaxis.tickvals=full.layout.xaxis.tickvals
        yield suffix,fig

def ppt_style_figure(go,fig):
    """Do not change the interactive chart. Give all PPT charts a common,
    full-slide 1200×560 logical canvas and render at four times resolution."""
    f=go.Figure(fig)
    old=f.layout.margin
    horizontal=any(t.type=='bar' and t.orientation=='h' for t in f.data)
    x2=getattr(f.layout,'xaxis2',None)
    is_dumbbell=bool(x2 is not None and x2.domain and x2.visible is False)
    is_pareto=any(t.type=='scatter' and t.name=='累積比例' for t in f.data)
    # Slide itself supplies the chart title. Keep legends separate from content.
    f.update_layout(title=dict(text=''),width=PPT_CHART_WIDTH,height=PPT_CHART_HEIGHT,
        autosize=False,paper_bgcolor='white',plot_bgcolor='white',
        font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=19,color='#203344'),
        margin=dict(l=max(55,int(old.l or 0)),r=max(45,int(old.r or 0),175 if horizontal else 0),
                    t=100 if f.layout.showlegend is not False else (80 if is_dumbbell else 28),
                    b=max(70,min(185,int(old.b or 70)))),uniformtext=dict(minsize=15,mode='show'))
    if f.layout.showlegend is not False:
        f.update_layout(legend=dict(orientation='h',x=.5,xanchor='center',y=1.05,yanchor='bottom',
            font=dict(size=17),bgcolor='rgba(255,255,255,0)',borderwidth=0))
    f.update_xaxes(tickfont=dict(size=17),title_font=dict(size=18),automargin=True)
    f.update_yaxes(tickfont=dict(size=17),title_font=dict(size=18),automargin=True)
    for tr in f.data:
        if tr.type in ('bar','scatter') and getattr(tr,'text',None) is not None:
            tr.textfont.update(size=17 if is_pareto else 18)
        if tr.type=='bar' and getattr(tr,'outsidetextfont',None) is not None:
            tr.outsidetextfont.update(size=17,color='#203344')
    for ann in f.layout.annotations:
        ann.font.update(size=17)
    # Increase contrast and preserve clear marker shapes in the report.
    if is_dumbbell:
        f.layout.margin.t=80
        f.layout.xaxis2.update(visible=False)
    # Monthly 2-axis chart must keep the whole date range on one slide.
    # Adapt labels to the actual number of slots, rather than enlarging
    # every monthly label to the generic 17–18 px export size.
    y2=getattr(f.layout,'yaxis2',None)
    if y2 is not None and y2.overlaying=='y' and f.layout.xaxis.tickmode=='array':
        n=len(f.layout.xaxis.tickvals) if f.layout.xaxis.tickvals is not None else 0
        dense=n>16
        month_font=max(10,min(17,int(360/max(n,1)))) if dense else 17
        value_font=max(10,min(16,int(340/max(n,1)))) if dense else 17
        f.update_layout(margin=dict(l=66,r=80,t=65,b=105),
                        uniformtext=dict(minsize=value_font,mode='show'))
        f.update_xaxes(tickfont=dict(size=month_font),tickangle=-55 if dense else -45)
        f.update_yaxes(tickfont=dict(size=16),title_font=dict(size=17))
        for tr in f.data:
            if tr.type=='bar' and tr.text is not None:
                tr.textfont.update(size=value_font)
                tr.outsidetextfont.update(size=value_font,color='#397fbe')
                tr.textangle=-55 if dense else 0
        for ann in f.layout.annotations:
            if ann.yref=='y2':
                ann.font.update(size=value_font)
                ann.textangle=-55 if dense else 0
                ann.yanchor='bottom'
                ann.yshift=8 if dense else 6
                # Separate annotations from the adjacent count label if
                # their normalized heights are similar.
                count=next((float(v) for tr in f.data if tr.type=='bar' and tr.yaxis=='y'
                            for x,v in zip(tr.x,tr.y) if abs(float(x)-(float(ann.x)-.4))<.001),None)
                if count is not None and abs(count/float(f.layout.yaxis.range[1])-float(ann.y)/float(f.layout.yaxis2.range[1]))<.10:
                    ann.yshift+=13
            elif ann.yref=='paper':
                ann.font.update(size=15)
        # Extra headroom for rotated labels, while retaining full-phase means.
        f.layout.yaxis.range=[0,float(f.layout.yaxis.range[1])*1.08]
        f.layout.yaxis2.range=[0,float(f.layout.yaxis2.range[1])*1.08]
    return f

def ppt_monthly_pages(go,combined,phases,scope,order_type):
    # One full chronological chart per scope, without slicing months.
    d=combined[combined['範圍'].eq(scope)&combined['改善階段'].isin(phases)].copy()
    if d.empty: return
    d['_phase_order']=d['改善階段'].map({p:i for i,p in enumerate(phases)})
    d=d.sort_values(['月份','_phase_order'],kind='stable').reset_index(drop=True)
    fig=monthly_combined_fig(go,d,phases,scope,order_type,DOWNTIME_TOTAL,False)
    if fig is None: return
    yield f'{d.iloc[0]["月份"]}–{d.iloc[-1]["月份"]}',fig

def pvf_ppt_report(g,tq,phases,windows,prod=None,include_monthly=True,month_layers=True,mode=COMBINED_MODES[0],include_trial_pareto=True):
    # Production notes have no reliable order-type field, so must not be
    # used in a normal-order-only report, even if passed by the caller.
    sub,stq=ppt_normal_scope(g,tq)
    if sub.empty: raise ValueError('選定期間無一般訂單試塗資料。')
    from pptx import Presentation
    from pptx.util import Inches,Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE,MSO_CONNECTOR
    from pptx.enum.text import PP_ALIGN,MSO_ANCHOR
    prs=Presentation(); prs.slide_width=Inches(13.333); prs.slide_height=Inches(7.5)
    prs._element.set('autoCompressPictures','0')
    navy='#203344'; blue='#397fbe'; green='#32978c'; orange='#d89537'; gray='#64748b'; pale='#e9eef2'
    def rgb(c): return RGBColor.from_string(c.lstrip('#'))
    def txt(sl,x,y,w,h,text,size=15,color=navy,bold=False,align=None):
        sh=sl.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
        tf=sh.text_frame; tf.clear(); tf.word_wrap=True; tf.margin_left=tf.margin_right=Inches(.025); tf.margin_top=tf.margin_bottom=Inches(.01)
        p=tf.paragraphs[0]; p.text=str(text); p.font.name='Microsoft JhengHei'; p.font.size=Pt(size); p.font.bold=bold; p.font.color.rgb=rgb(color)
        if align is not None: p.alignment=align
        return sh
    def rect(sl,x,y,w,h,color):
        if h<=0 or w<=0: return
        sh=sl.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(x),Inches(y),Inches(w),Inches(h)); sh.fill.solid(); sh.fill.fore_color.rgb=rgb(color); sh.line.fill.background(); return sh
    def line(sl,x1,y1,x2,y2,color='#ccd4db',width=1):
        sh=sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Inches(x1),Inches(y1),Inches(x2),Inches(y2)); sh.line.color.rgb=rgb(color); sh.line.width=Pt(width)
    def slide(title,foot=''):
        sl=prs.slides.add_slide(prs.slide_layouts[6]); rect(sl,.42,.32,.08,.54,blue); txt(sl,.62,.25,12.1,.7,title,25 if len(title)<=40 else 22,bold=True)
        line(sl,.45,6.92,12.85,6.92)
        txt(sl,.48,6.98,11.7,.46,foot,11,gray); txt(sl,12.25,7.0,.55,.38,str(len(prs.slides)),10,gray,align=PP_ALIGN.RIGHT)
        return sl
    def table(title,frame,note='',nrows=7):
        if frame.empty: return
        nrows=min(7,nrows)
        for offset in range(0,len(frame),nrows):
            sub=frame.iloc[offset:offset+nrows]; cols=list(sub.columns)
            sl=slide(title+(f'（{offset//nrows+1}/{int(np.ceil(len(frame)/nrows))}）' if len(frame)>nrows else ''),note)
            tb=sl.shapes.add_table(len(sub)+1,len(cols),Inches(.50),Inches(1.18),Inches(12.3),Inches(min(5.42,.65*(len(sub)+1)))).table
            if cols[0]=='序號' and len(cols)==5:
                for i,w in enumerate([.70,4.25,2.15,2.60,2.60]): tb.columns[i].width=Inches(w)
            elif len(cols)>1:
                first=min(4.0,max(2.5,12.3/len(cols)*1.40)); tb.columns[0].width=Inches(first)
                for i in range(1,len(cols)): tb.columns[i].width=Inches((12.3-first)/(len(cols)-1))
            for j,values in enumerate([cols,*list(sub.itertuples(index=False,name=None))]):
                for i,v in enumerate(values):
                    c=tb.cell(j,i); c.text=fmt(v); c.margin_left=c.margin_right=Inches(.07); c.margin_top=c.margin_bottom=Inches(.04); c.vertical_anchor=MSO_ANCHOR.MIDDLE
                    c.fill.solid(); c.fill.fore_color.rgb=rgb(navy if j==0 else '#f0f4f7' if j%2 else '#ffffff')
                    for p in c.text_frame.paragraphs:
                        p.font.name='Microsoft JhengHei'; p.font.size=Pt(17 if len(cols)<=5 else 15 if len(cols)<=6 else 13); p.font.color.rgb=rgb('#ffffff' if j==0 else navy); p.font.bold=j==0
                        p.alignment=PP_ALIGN.LEFT if i==0 else PP_ALIGN.CENTER
    import plotly.graph_objects as go
    from PIL import Image
    def chart_png(fig):
        try:
            styled=ppt_style_figure(go,fig)
            return styled.to_image(format='png',width=PPT_CHART_WIDTH,height=PPT_CHART_HEIGHT,scale=PPT_CHART_SCALE)
        except Exception as ex:
            raise RuntimeError('Plotly 高解析圖表輸出失敗；請確認 plotly、kaleido、Chrome 及中文字型。'+str(ex)) from ex
    def chart_slide(title,fig,note=''):
        if fig is None: return
        sl=slide(title,note)
        b=chart_png(fig)
        iw,ih=Image.open(io.BytesIO(b)).size
        x,y,w,h=.48,1.05,12.37,5.78
        scale=min(w/iw,h/ih)
        sl.shapes.add_picture(io.BytesIO(b),Inches(x+(w-iw*scale)/2),Inches(y+(h-ih*scale)/2),
                              width=Inches(iw*scale),height=Inches(ih*scale))
    def section(coat,description):
        sl=prs.slides.add_slide(prs.slide_layouts[6])
        rect(sl,0,0,13.333,.17,blue if coat==MAIN_COATS[0] else green)
        txt(sl,.7,2.0,11.85,.85,coat,36,bold=True)
        txt(sl,.74,3.05,11.75,.65,description,21,gray)
    def monthly(scope,eff):
        for span,fig in ppt_monthly_pages(go,eff['Task2_月別試塗與停機'],phases,scope,NORMAL):
            chart_slide(scope+'｜月別試塗與停機 '+span,fig,
                '藍柱：試塗次數；橙柱：停機分鐘。全部月份同圖比較；虛線為各階段月均試塗次數。')
    # Cover and comparable sample context.
    sl=prs.slides.add_slide(prs.slide_layouts[6]); rect(sl,0,0,13.333,.17,blue)
    txt(sl,.7,1.02,11.9,.8,'43CP PVF 一般訂單改善成效',34,bold=True)
    txt(sl,.74,2.02,11.8,.58,'試塗效率｜面漆 Topcoat｜底漆 Primer coat',22,gray)
    for i,(ph,(a,b)) in enumerate(zip(phases,windows)):
        txt(sl,.76,3.02+i*.46,11.7,.45,f'{ph}：{a:%Y/%m/%d} – {b:%Y/%m/%d}',18)
    txt(sl,.76,5.02,11.7,1.3,'資料來源：一般訂單試塗紀錄；生產備註無訂單類型，未納入。\nPareto 計數：'+mode,17,gray)
    eff=coating_efficiency(sub,stq,phases)
    dec=decision_analysis(stq,phases)
    over=eff['Task2_整體效率']
    unit_note='相對變化＝（末期－首期）÷首期×100%；首期0或資料不足顯示—。'
    summary_note='平均停機以有效配對計算；配對量與總量不同才另列。NG率括號為NG／已知結果。相對變化以首期為基準，次數僅為樣本量。'
    table('一般訂單｜改善成效總覽',ppt_overview_table(over,dec,phases),summary_note)
    all_coats=dec['總覽'][dec['總覽']['塗層'].isin(MAIN_COATS)]
    chart_slide('改善前後｜面漆與底漆試塗負荷',
        decision_rate_fig(go,all_coats,phases,'面漆／底漆｜異常相關試塗率',
            metric='相關試塗率 (%)',count='相關試塗',denom='已知試塗'),
        '相關試塗含NG及改善目的的OK；括號為相關試塗次數／全部已知試塗次數。各塗層可重疊，非實際NG率。')
    if include_monthly: monthly(MONTHLY_SCOPE_ALL,eff)
    pmode='當次異常依據且NG' if mode==COMBINED_MODES[1] else '相關試塗次數'
    pp=pareto_tables(stq,phases)
    for coat in MAIN_COATS:
        section(coat,'一般訂單｜試塗效率、品質改善、主要異常與色號')
        overview=dec['總覽'][dec['總覽']['塗層'].eq(coat)]
        layer=eff['Task2_塗層效率'][eff['Task2_塗層效率']['塗層'].eq(coat)]
        # Aggregate NG rates and k/N already appear in the executive summary.
        # Only layer-specific supplemental efficiency metrics belong here.
        table(coat+'｜補充試塗效率',
            ppt_metric_table(layer,phases,[('每次關聯平均停機','關聯平均停機 (min/次)',' min/次')]),
            '停機為關聯案件整筆時間÷有效配對試塗次數，兩層不可加總。'+unit_note)
        if include_monthly and month_layers: monthly(coat,eff)
        # Outcome/repair composition is new evidence, not just a repeat of
        # the overall rate. Omit a chart with only one nonzero component.
        populated=sum(overview[c].fillna(0).gt(0).any() for c in DECISION_GROUPS)
        if populated>1:
            chart_slide(coat+'｜異常與改善試塗負荷',decision_work_fig(go,overview,phases,[coat]),DECISION_WORK_NOTE)
        raw=dec['異常'][dec['異常']['塗層'].eq(coat)]
        active=raw.groupby('項目')['當次異常NG'].sum()
        strict=raw[raw['項目'].isin(active[active.gt(0)].index)]
        for suffix,fig in ppt_defect_comparison_pages(go,strict,phases,coat):
            chart_slide(coat+'｜各異常率與改善幅度'+suffix,fig,
                'NG率分母為已知結果；改善幅度＝（首期－末期）÷首期。首期0%且末期有NG列新增異常，不計相對幅度。')
        _,excluded=decision_relative_data(strict,phases)
        table(coat+'｜無法比較的異常',excluded,'缺少有效分母時不計改善。')
        # All phase Paretos get an entire slide. Dense plots use numbered
        # categories and a complete editable lookup table, not tiny labels.
        for ph in phases:
            h=pp[pp['塗層'].eq(coat)&pp['計數方式'].eq(pmode)&pp['改善階段'].eq(ph)].copy()
            fig=coating_pareto_fig(go,h,coat,ph,pmode)
            if fig is None: continue
            rank_ids=[f'{i:02d}' for i in range(1,len(h)+1)]
            dense=len(h)>10 or max(h['異常項目'].astype(str).map(len))>12
            if dense:
                fig.layout.xaxis.ticktext=[f"{i}<br>{v:.2f}%" if len(h)<=20 else i for i,v in zip(rank_ids,h['占比 (%)'])]
                fig.layout.xaxis.tickangle=0
                fig.layout.margin.b=86
                fig.layout.xaxis.title.text='異常序號（對照次頁明細）'
                for tr in fig.data:
                    if tr.type=='scatter' and tr.name=='累積比例':
                        cv=h['累積占比 (%)'].tolist()
                        stride=max(1,int(np.ceil(len(h)/7)))
                        tr.text=[f'{v:.2f}%' if i%stride==0 or i==len(h)-1 else '' for i,v in enumerate(cv)]
                note='異常項次占比，非生產不良率；各序號的名稱、次數及比例見後續明細。'
            else:
                # Keep the actual App labels for smaller Pareto charts.
                fig.layout.xaxis.tickangle=-35
                fig.layout.margin.b=max(145,int(fig.layout.margin.b or 0))
                note='各異常占比及累積比例以同一階段異常項次為分母；非生產不良率。'
            chart_slide(coat+'｜'+ph+' 異常 Pareto',fig,note)
            if dense:
                detail=h[['異常項目','次數','占比 (%)','累積占比 (%)']].copy()
                detail.insert(0,'序號',rank_ids)
                for c in ['占比 (%)','累積占比 (%)']: detail[c]=detail[c].map(lambda v:f'{v:.2f}%')
                table(coat+'｜'+ph+' Pareto 序號明細',detail,'圖中序號對照及完整項次；分母為同階段同塗層異常項次總合。')
        code_label=coat
        codes=dec['色號'][dec['色號']['塗層'].eq(code_label)]
        if not codes.empty:
            code_rank=decision_rank(codes,phases,DECISION_SAMPLE)
            code_rank['相對變化 (%)']=code_rank['相對下降 (%)'].map(lambda v:f'{-v:+.2f}%' if pd.notna(v) else '—')
            cd=dec['色號異常']; cd=cd[cd['塗層'].eq(code_label)&cd['改善階段'].eq(phases[-1])&cd['當次異常NG'].gt(0)].sort_values('當次異常NG',ascending=False)
            reasons={c:'；'.join(f"{r['異常項目']} ({int(r['當次異常NG'])}次)" for _,r in h.head(2).iterrows()) for c,h in cd.groupby('塗料代碼')}
            code_rank['末期主要異常']=code_rank['項目'].map(reasons).fillna('—')
            title='各面漆色號改善前後異常統計表' if coat==MAIN_COATS[0] else '各底漆色號改善前後異常統計表'
            table(title,code_rank[['項目',*phases,'相對變化 (%)','判讀','末期主要異常']].rename(columns={'項目':'塗料代碼'}),
                '各期：NG次數／已知OK、NG試塗次數（%）；N<5或僅單期不判定改善。Primer coat為正面底漆；背面底漆不納入此報告。',nrows=5)
    sl=slide('判讀限制與後續重點')
    txt(sl,.65,1.22,11.9,1.04,'• 僅一般訂單；試塗樣本數不同，品質改善以NG率而非原始項次判讀。\n• 異常相關試塗包含改善目的，不等於當次NG。',19)
    txt(sl,.65,2.68,11.9,1.3,'• 關聯停機為整筆案件時間，面漆與底漆不可加總。\n• 生產備註缺乏訂單類型及產量分母，本報告不混入生產異常。',19)
    txt(sl,.65,4.45,11.9,1.0,'• 針對末期主要異常及少樣本色號，回查原始試塗紀錄與實際結果。',19)
    stream=io.BytesIO(); prs.save(stream); return stream.getvalue()

def report_view(st,g,tq,phases,windows,prod):
    st.header('Task 4｜一般訂單分析報告輸出')
    st.caption('暫時僅輸出一般訂單：整體效率、面漆 Topcoat 與底漆 Primer coat（正面底漆）各自獨立章節；背面底漆不納入分層PPT。生產備註無訂單類型，暫不納入PPT；Task 3綜合分析仍保留。')
    sub,stq=ppt_normal_scope(g,tq)
    if sub.empty:
        st.warning('選定期間內無一般訂單試塗資料。'); return
    include_monthly=st.checkbox('包含整體及面漆／底漆月別試塗與停機圖',True,key='report_month_v38')
    mode=st.radio('Pareto試塗計數方式',COMBINED_MODES,horizontal=True,key='report_mode')
    st.caption('精簡報告：新增面漆／底漆試塗負荷比較；各範圍月別試塗與停機圖完整呈現於單一投影片，不拆頁。各異常率與改善幅度合併一圖。高解析PNG（4800×2240）；表格可編輯。')
    sig=hashlib.sha256((APP_VERSION+str(windows)+str(include_monthly)+mode+sub.to_json(date_format='iso',force_ascii=False)+stq['逐次異常明細'].to_json(date_format='iso',force_ascii=False)+stq['已定位異常來源'].to_json(date_format='iso',force_ascii=False)).encode()).hexdigest()
    if st.button('產生一般訂單 PPT 改善成效簡報',type='primary'):
        try:
            with st.spinner('建立高解析PPT，請稍候…'):
                data=pvf_ppt_report(sub,stq,phases,windows,None,include_monthly,True,mode,True)
                st.session_state['pvf_ppt_export']=(sig,data)
        except ImportError as ex: st.error('無法建立PPT：請確認 requirements.txt 的 python-pptx、plotly、kaleido。'+str(ex))
        except Exception as ex: st.error('PPT產生失敗：'+str(ex))
    old=st.session_state.get('pvf_ppt_export')
    if old and old[0]==sig:
        st.download_button('下載 PPT 簡報',old[1],'43CP_PVF_一般訂單_改善成效.pptx',mime='application/vnd.openxmlformats-officedocument.presentationml.presentation',type='primary')


# Task 5: historical Multi-PASS repair context, deliberately isolated
# from the evidence-based Task 1–4 classification and report.
TASK5_CUTOFF=dt.date(2024,8,30)
TASK5_TARGETS=('針孔','凹點')
TASK5_SCOPE='一般＋多PASS'
TASK5_RULE='歷史多PASS補列（依確認規則，非當次NG證據）'
TASK5_NOTE='2024/08/30（含）前，多PASS每一已知試塗補列針孔、凹點各1次；若同次已記錄同項則不重複。2024/08/31起僅採既有試塗紀錄。新增補列依表面缺陷分析假設歸入面漆 Topcoat（非原始塗層證據）；非獨立缺陷檢驗或當次NG證據。'

# Task 5 only: selectable monitoring categories, not proven root causes.
TASK5_FOCUS_DEFAULT=('針孔','凹點','流動性不佳','黏度過高','黏度過低','黏度異常（方向未註明）',
                    '髮絲紋','縮孔','橘皮','流掛','火山孔','氣泡','浮色')
TASK5_FOCUS_NOTE='依選定塗料品質／搖變性相關項目追蹤，非根因證實。各期分母為全部已知試塗；同次同層只計一次。歷史補列規則不變。'

def task5_default_windows(lo,hi):
    return [(min(lo,TASK5_CUTOFF),TASK5_CUTOFF),
            (TASK5_CUTOFF+dt.timedelta(days=1),max(hi,TASK5_CUTOFF+dt.timedelta(days=1)))]

def task5_item(value):
    # Traditional/Simplified labels for the two explicitly confirmed items.
    return str(value).strip().replace('针孔','針孔').replace('凹点','凹點')

def task5_data(g,tq,phases):
    """One physical trial key in denominator; one trial×item in numerator.
    Preserve the original order type and outcome, including OK/unknown.
    No new trials. Task 5 alone assigns added historical surface items to Topcoat, explicitly as an analytical assumption."""
    ev=g[g['訂單類型'].isin([NORMAL,MULTI])].drop_duplicates('事件編號')
    b=tq['逐次異常明細'].copy().drop_duplicates(TRIAL_KEY)
    b=b[b['事件編號'].isin(ev['事件編號'])&b['改善階段'].isin(phases)].copy()
    b['訂單類型']=b['事件編號'].map(ev.set_index('事件編號')['訂單類型'])
    dates=pd.to_datetime(b[DATE],errors='coerce').dt.normalize()
    eligible=b['訂單類型'].eq(MULTI)&dates.le(pd.Timestamp(TASK5_CUTOFF))
    b['歷史多PASS規則命中']=eligible
    f=tq['已定位異常來源'].copy()
    fields=TRIAL_KEY+['異常項目','來源','原始塗層','分析塗層','判定依據','歷史規則命中']
    existing={}
    keys=set(b[TRIAL_KEY].itertuples(index=False,name=None))
    valid=set(b.loc[eligible,TRIAL_KEY].itertuples(index=False,name=None))
    for _,r in f.iterrows():
        k=tuple(r[c] for c in TRIAL_KEY)
        if k not in keys or pd.isna(r['異常內容']): continue
        item=task5_item(r['異常內容'])
        if not item: continue
        rec=existing.setdefault((*k,item),{**dict(zip(TRIAL_KEY,k)),'異常項目':item,
            '來源':'原試塗紀錄','原始塗層':[],'判定依據':[],'歷史規則命中':False})
        for col,in_col in [('原始塗層','異常塗層'),('判定依據','判定依據')]:
            val=r.get(in_col,'')
            if pd.notna(val) and str(val) and str(val) not in rec[col]:
                rec[col].append(str(val))
    for k in valid:
        for item in TASK5_TARGETS:
            if (*k,item) in existing:
                existing[(*k,item)]['歷史規則命中']=True
                continue
            existing[(*k,item)]={**dict(zip(TRIAL_KEY,k)),'異常項目':item,
                '來源':TASK5_RULE,'原始塗層':['未指定'],'判定依據':[TASK5_NOTE],'歷史規則命中':True}
    records=[]
    for rec in existing.values():
        row=dict(rec)
        # Original classifications remain unchanged. Only added historical
        # surface items are assigned to Topcoat in Task 5; not to Primer.
        row['分析塗層']='面漆' if row['來源']==TASK5_RULE else '；'.join(row['原始塗層'])
        for col in ['原始塗層','判定依據']: row[col]='；'.join(row[col])
        records.append(row)
    hits=pd.DataFrame(records,columns=fields).merge(
        b[[c for c in TRIAL_KEY+[DATE,'改善階段','訂單類型','訂單號碼','試塗結果','面漆代碼'] if c in b]],
        on=TRIAL_KEY,how='inner',validate='many_to_one')
    hits=hits.sort_values([DATE,*TRIAL_KEY,'異常項目']).reset_index(drop=True)
    items=sorted(set(hits['異常項目'])|set(TASK5_TARGETS))
    summary=[]; rates=[]; key_rates=[]; layer_rates=[]; pareto=[]
    def ntr(d): return len(d[TRIAL_KEY].drop_duplicates())
    def rate(k,n): return 100*k/n if n else np.nan
    for ph in phases:
        bs=b[b['改善階段'].eq(ph)]; hs=hits[hits['改善階段'].eq(ph)]
        es=ev[ev['改善階段'].eq(ph)]
        n=len(bs); target=hs[hs['異常項目'].isin(TASK5_TARGETS)]
        new=hs[hs['來源'].eq(TASK5_RULE)]
        related=ntr(hs); targetn=ntr(target)
        _,_,paired,minutes,avg=paired_stop_totals(matched_downtime_rows(es,bs))
        summary.append({'改善階段':ph,'實際已知試塗次數':n,
             '一般訂單試塗':int(bs['訂單類型'].eq(NORMAL).sum()),'多PASS試塗':int(bs['訂單類型'].eq(MULTI).sum()),
             '歷史規則命中試塗':int(bs['歷史多PASS規則命中'].sum()),'新增補列異常項次':len(new),
             '任一異常相關試塗次數':related,'任一異常相關試塗率 (%)':rate(related,n),
             '針孔或凹點相關試塗次數':targetn,'針孔或凹點相關試塗率 (%)':rate(targetn,n),
             '原始結果未確認試塗':int((~bs['試塗結果'].isin(['OK','NG'])).sum()),
             '試塗次數待確認案件':int(es['試塗次數'].isna().sum()),
             '可配對試塗次數':paired,'可配對停機 (min)':minutes,'平均停機 (min/次)':avg})
        for name,k in [('任一異常相關',related),('針孔或凹點相關',targetn)]:
            key_rates.append({'項目':name,'改善階段':ph,'相關次數':k,'已知總試塗次數':n,'相關試塗率 (%)':rate(k,n)})
        # A trial may involve both coats; each layer is a unique-trial union.
        # Never infer the primer from a generic/unresolved or back-side label.
        for label in MAIN_COATS:
            layers=set(TRIAL_LAYERS[label])
            matched=hs[hs['分析塗層'].map(lambda v:bool(layers.intersection(str(v).split('；')))).astype(bool)]
            k=ntr(matched)
            layer_rates.append({'項目':label,'改善階段':ph,'相關次數':k,'已知總試塗次數':n,
                '相關試塗率 (%)':rate(k,n),
                '歷史補列相關試塗次數':ntr(matched[matched['來源'].eq(TASK5_RULE)])})
        for name in items:
            h=hs[hs['異常項目'].eq(name)]; k=len(h)
            rates.append({'項目':name,'改善階段':ph,'相關次數':k,'已知總試塗次數':n,
                          '相關試塗率 (%)':rate(k,n),'原紀錄次數':int(h['來源'].eq('原試塗紀錄').sum()),
                          '歷史補列次數':int(h['來源'].eq(TASK5_RULE).sum())})
        counts=hs.groupby('異常項目').size().rename('次數').reset_index()
        if not counts.empty:
            counts=counts.sort_values(['次數','異常項目'],ascending=[False,True]).reset_index(drop=True)
            counts['占比 (%)']=100*counts['次數']/counts['次數'].sum()
            counts['累積占比 (%)']=(100*counts['次數'].cumsum()/counts['次數'].sum()).clip(0,100)
            counts.loc[counts.index[-1],'累積占比 (%)']=100.
            counts['改善階段']=ph
            pareto.append(counts)
    return {'試塗':b,'異常明細':hits,'總覽':pd.DataFrame(summary),
            '重點率':pd.DataFrame(key_rates),'塗層率':pd.DataFrame(layer_rates),'各項率':pd.DataFrame(rates),
            'Pareto':pd.concat(pareto,ignore_index=True) if pareto else pd.DataFrame(columns=['異常項目','次數','占比 (%)','累積占比 (%)','改善階段'])}

def task5_compare(frame,phases):
    rows=[]
    for name,h in frame.groupby('項目',sort=False):
        a,z=h.set_index('改善階段').reindex(phases).iloc[[0,-1]].to_dict('records')
        r0,r1=a['相關試塗率 (%)'],z['相關試塗率 (%)']
        good=pd.notna(r0) and pd.notna(r1)
        row={'異常項目':name}
        for ph,r in zip([phases[0],phases[-1]],[a,z]):
            row[ph]=f"{int(r['相關次數'])}/{int(r['已知總試塗次數'])} ({r['相關試塗率 (%)']:.2f}%)" if pd.notna(r['相關試塗率 (%)']) else '—'
        row['增減（百分點）']=r1-r0 if good else np.nan
        row['相對下降 (%)']=100*(r0-r1)/r0 if good and r0>0 else np.nan
        row['判讀']=('資料不足' if not good else '末期未記錄／未補列' if r0>0 and r1==0 else
                     '下降' if r1<r0 else '上升' if r1>r0 else '無變化')
        rows.append(row)
    return pd.DataFrame(rows)

def task5_rate_fig(go,frame,phases,title,items):
    if not items or not frame['相關試塗率 (%)'].notna().any(): return None
    fig=go.Figure()
    for ph,color in zip(phases,['#64748b','#32978c']):
        q=frame[frame['改善階段'].eq(ph)].set_index('項目').reindex(items)
        v=q['相關試塗率 (%)']; k=q['相關次數']; n=q['已知總試塗次數']
        labels=[f'{r:.2f}% ({int(a)}/{int(b)})' if pd.notna(r) and b>0 else '' for r,a,b in zip(v,k,n)]
        fig.add_bar(name=ph,y=items,x=v,orientation='h',marker_color=color,text=labels,
                    textposition='outside',textangle=0,cliponaxis=False,
                    hovertemplate='%{y}<br>%{text}<extra>%{fullData.name}</extra>')
    fig.update_layout(title=dict(text=title,x=.5),barmode='group',template='plotly_white',
        height=max(300,65*len(items)+130),margin=dict(l=30,r=160,t=92,b=45),
        legend=dict(orientation='h',x=.5,xanchor='center',y=1.04,yanchor='bottom'),
        font=dict(family='Microsoft JhengHei, Noto Sans CJK TC, Arial',size=13))
    fig.update_xaxes(range=[0,110],tickvals=[0,20,40,60,80,100],ticksuffix='%',title='相關試塗率（%）',automargin=True)
    fig.update_yaxes(categoryorder='array',categoryarray=items[::-1],automargin=True)
    return fig

def task5_layer_item_rates(d,phases):
    """Same Task 5 denominator across layers; unique trial/defect within layer."""
    h=d['異常明細']; b=d['試塗']; rows=[]
    for coat in MAIN_COATS:
        layer=set(TRIAL_LAYERS[coat])
        q=h[h['分析塗層'].map(lambda v:bool(layer.intersection(str(v).split('；')))).astype(bool)]
        for ph in phases:
            n=len(b[b['改善階段'].eq(ph)])
            sub=q[q['改善階段'].eq(ph)]
            for item in sorted(q['異常項目'].unique()):
                a=sub[sub['異常項目'].eq(item)].drop_duplicates(TRIAL_KEY)
                k=len(a)
                rows.append({'塗層':coat,'項目':item,'改善階段':ph,'相關次數':k,
                    '已知總試塗次數':n,'相關試塗率 (%)':100*k/n if n else np.nan,
                    '歷史補列次數':int(a['來源'].eq(TASK5_RULE).sum())})
    return pd.DataFrame(rows,columns=['塗層','項目','改善階段','相關次數','已知總試塗次數','相關試塗率 (%)','歷史補列次數'])

def task5_comparison_data(frame,phases):
    # Reuse chart geometry only; these are related-trial rates, NOT NG rates.
    adapted=frame.rename(columns={'相關次數':'當次異常NG','已知總試塗次數':'結果已知',
                                  '相關試塗率 (%)':'當次異常NG率 (%)'})
    return decision_relative_data(adapted,phases)

def task5_comparison_fig(go,frame,phases,coat,kind,data=None,suffix=''):
    if data is None: data,_=task5_comparison_data(frame,phases)
    if kind=='dumbbell':
        fig=decision_dumbbell_fig(go,frame,phases,coat,data=data,suffix=suffix)
        if fig is not None:
            fig.update_layout(title_text=coat+'｜改善前後異常相關試塗率對比'+suffix)
            # Explicitly target the primary x axis; xaxis2 is the fixed label column.
            fig.layout.xaxis.title.text='相關試塗率 (%)'
    else:
        fig=decision_delta_fig(go,frame,phases,coat,data=data,suffix=suffix)
        if fig is not None:
            # Labels are horizontal and the signed value is relative, not a percentage-point difference.
            fig.update_traces(textangle=0,selector=dict(type='bar'))
    return fig

def task5_compare_pages(go,frame,phases,coat,kind,max_rows=12):
    data,_=task5_comparison_data(frame,phases)
    if kind=='relative': data,_=decision_relative_groups(data)
    data=decision_compare_order(data,kind)
    total=int(np.ceil(len(data)/max_rows))
    for i in range(total):
        suffix=f'（{i+1}/{total}）' if total>1 else ''
        fig=task5_comparison_fig(go,frame,phases,coat,kind,data.iloc[i*max_rows:(i+1)*max_rows],suffix)
        if fig is not None: yield suffix,fig

def task5_monthly_data(g,tq,phases):
    # No synthetic trials or durations: original physical counts and stop records.
    counts=monthly_trial_counts(tq,phases)
    downtime=monthly_downtime(g,tq,phases)
    monthly=monthly_combined_data(counts,downtime,phases)
    return monthly[monthly['範圍'].eq(MONTHLY_SCOPE_ALL)].copy()

def task5_monthly_fig(go,monthly,phases):
    fig=monthly_combined_fig(go,monthly,phases,MONTHLY_SCOPE_ALL,'',DOWNTIME_TOTAL,False)
    if fig is not None: fig.update_layout(title_text='月別試塗次數與停機時間')
    return fig

def task5_pareto_fig(go,p,phase):
    h=p[p['改善階段'].eq(phase)]
    fig=coating_pareto_fig(go,h,TASK5_SCOPE,phase,'相關試塗項次')
    if fig is not None: fig.update_layout(title_text=f'{phase}｜異常 Pareto（{int(h["次數"].sum())} 項次）')
    return fig

def task5_focus_data(d,layer_items,phases,selected):
    # Filter only the numerator. Never modify the physical trial denominator.
    selected=list(dict.fromkeys(selected))
    h=d['異常明細']; b=d['試塗']
    h=h[h['異常項目'].isin(selected)].copy()
    rows=[]; pareto=[]
    for ph in phases:
        hs=h[h['改善階段'].eq(ph)]
        n=len(b[b['改善階段'].eq(ph)][TRIAL_KEY].drop_duplicates())
        for coat in MAIN_COATS:
            layers=set(TRIAL_LAYERS[coat])
            m=hs[hs['分析塗層'].map(lambda v:bool(layers.intersection(str(v).split('；')))).astype(bool)]
            k=len(m[TRIAL_KEY].drop_duplicates())
            rows.append({'項目':coat,'改善階段':ph,'相關次數':k,'已知總試塗次數':n,
                '相關試塗率 (%)':100*k/n if n else np.nan,
                '歷史補列相關試塗次數':len(m[m['來源'].eq(TASK5_RULE)][TRIAL_KEY].drop_duplicates())})
        counts=hs.groupby('異常項目').size().rename('次數').reset_index()
        if not counts.empty:
            counts=counts.sort_values(['次數','異常項目'],ascending=[False,True]).reset_index(drop=True)
            counts['占比 (%)']=100*counts['次數']/counts['次數'].sum()
            counts['累積占比 (%)']=(100*counts['次數'].cumsum()/counts['次數'].sum()).clip(0,100)
            counts.loc[counts.index[-1],'累積占比 (%)']=100.
            counts['改善階段']=ph
            pareto.append(counts)
    return {'選定項目':selected,'異常明細':h,
        '塗層率':pd.DataFrame(rows),
        '各項率':d['各項率'][d['各項率']['項目'].isin(selected)].copy(),
        '分層率':layer_items[layer_items['項目'].isin(selected)].copy(),
        'Pareto':pd.concat(pareto,ignore_index=True) if pareto else d['Pareto'].iloc[:0].copy()}

def task5_focus_pareto_fig(go,focus,ph):
    p=focus['Pareto']
    fig=task5_pareto_fig(go,p,ph)
    if fig is not None:
        fig.update_layout(title_text=f'{ph}｜搖變性相關異常 Pareto（{int(p.loc[p["改善階段"].eq(ph),"次數"].sum())} 項次）')
    return fig

def task5_focus_view(st,go,d,layer_items,phases):
    st.subheader('塗料品質改善成效｜搖變性')
    st.caption('重點追蹤針孔、凹點及流動性、黏度、塗膜外觀相關項目。膜厚、色差、光澤及設備類等預設不納入；外觀缺陷可能另有製程原因，請依確認結果調整。')
    available=set(d['各項率'].loc[d['各項率']['相關次數'].gt(0),'項目'])|set(TASK5_TARGETS)
    defaults=[x for x in TASK5_FOCUS_DEFAULT if x in available]
    options=defaults+sorted(available-set(defaults))
    selected=st.multiselect('搖變性／塗料品質相關異常項目',options,default=defaults,key='t5_focus_items')
    focus=task5_focus_data(d,layer_items,phases,selected)
    if not selected:
        st.info('未選定項目，不顯示專項分析。')
        return focus
    st.caption(TASK5_FOCUS_NOTE)
    if focus['異常明細'].empty:
        st.info('選定項目於期間內無相關紀錄；不代表已驗證零缺陷。')
        return focus
    decision_show(st,task5_rate_fig(go,focus['塗層率'],phases,
        '搖變性相關｜面漆／底漆試塗率',MAIN_COATS),'t5_focus_layers')
    st.dataframe(task5_compare(focus['塗層率'],phases).rename(columns={'異常項目':'塗層'}).round(2),hide_index=True,use_container_width=True)
    st.markdown('#### 搖變性相關異常 Pareto｜改善前後')
    for ph in phases:
        fig=task5_focus_pareto_fig(go,focus,ph)
        if fig is None: st.caption(ph+'：選定項目無異常紀錄。')
        else: decision_show(st,fig,'t5_focus_pareto_'+ph)
    st.caption('Pareto占比依選定異常項次重新計算；累積比例100%。不能視為試塗率。')
    coat=st.radio('專項分析塗層',MAIN_COATS,horizontal=True,key='t5_focus_coat')
    q=focus['分層率'][focus['分層率']['塗層'].eq(coat)]
    if q.empty: st.info('此塗層無選定項目相關紀錄。')
    else:
        st.markdown('#### 改善前後異常相關試塗率對比')
        decision_show(st,task5_comparison_fig(go,q,phases,coat+'｜搖變性相關','dumbbell'),'t5_focus_dumbbell')
        st.markdown('#### 各異常項目改善成效（%）')
        decision_show(st,task5_comparison_fig(go,q,phases,coat+'｜搖變性相關','relative'),'t5_focus_relative')
        st.caption('正值＝相對下降；負值＝上升。改善前0%不計相對改善；未記錄不代表實際零缺陷。')
        st.dataframe(task5_compare(q,phases).round(2),hide_index=True,use_container_width=True)
    return focus


def task5_ppt_report(d,layer_items,monthly,phases,windows,focus=None):
    """Independent Task 5 export with the same Plotly figures as the App."""
    from pptx import Presentation
    from pptx.util import Inches,Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN,MSO_ANCHOR
    from PIL import Image
    import plotly.graph_objects as go
    prs=Presentation(); prs.slide_width=Inches(13.333); prs.slide_height=Inches(7.5)
    prs._element.set('autoCompressPictures','0')
    navy='203344'; blue='397FBE'; gray='64748B'
    def txt(sl,x,y,w,h,text,size=15,color=navy,bold=False):
        sh=sl.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
        tf=sh.text_frame; tf.clear(); tf.word_wrap=True
        tf.margin_left=tf.margin_right=Inches(.025); tf.margin_top=tf.margin_bottom=Inches(.01)
        p=tf.paragraphs[0]; p.text=str(text); p.font.name='Microsoft JhengHei'; p.font.size=Pt(size)
        p.font.bold=bold; p.font.color.rgb=RGBColor.from_string(color)
        return sh
    def slide(title,note=''):
        sl=prs.slides.add_slide(prs.slide_layouts[6])
        rect=sl.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(.42),Inches(.32),Inches(.08),Inches(.54))
        rect.fill.solid();rect.fill.fore_color.rgb=RGBColor.from_string(blue);rect.line.fill.background()
        txt(sl,.62,.25,12.1,.70,title,25,bold=True)
        txt(sl,.48,6.94,11.7,.50,note,10,gray)
        txt(sl,12.31,6.96,.50,.35,str(len(prs.slides)),10,gray)
        return sl
    def chart(title,fig,note=''):
        if fig is None:return
        sl=slide(title,note)
        styled=ppt_style_figure(go,fig)
        # Dense Pareto tick names need their full margin and smaller horizontal spacing.
        if 'Pareto' in title:
            n=len(styled.layout.xaxis.tickvals) if styled.layout.xaxis.tickvals is not None else 0
            if n>10:
                styled.update_xaxes(tickfont=dict(size=max(10,min(15,170//n))),tickangle=-45)
        try: png=styled.to_image(format='png',width=PPT_CHART_WIDTH,height=PPT_CHART_HEIGHT,scale=PPT_CHART_SCALE)
        except Exception as ex: raise RuntimeError('Plotly 高解析圖表輸出失敗；請確認 plotly、kaleido、Chrome 及中文字型。'+str(ex)) from ex
        iw,ih=Image.open(io.BytesIO(png)).size; x,y,w,h=.48,1.05,12.37,5.78; scale=min(w/iw,h/ih)
        sl.shapes.add_picture(io.BytesIO(png),Inches(x+(w-iw*scale)/2),Inches(y+(h-ih*scale)/2),width=Inches(iw*scale),height=Inches(ih*scale))
    def table(title,frame,note=''):
        if frame.empty:return
        for offset in range(0,len(frame),7):
            q=frame.iloc[offset:offset+7]; sl=slide(title+(f'（{offset//7+1}）' if len(frame)>7 else ''),note)
            tb=sl.shapes.add_table(len(q)+1,len(q.columns),Inches(.5),Inches(1.22),
                Inches(12.3),Inches(min(5.4,.65*(len(q)+1)))).table
            first=4.4;tb.columns[0].width=Inches(first)
            for j in range(1,len(q.columns)):tb.columns[j].width=Inches((12.3-first)/(len(q.columns)-1))
            for i,values in enumerate([list(q.columns),*list(q.itertuples(index=False,name=None))]):
                for j,v in enumerate(values):
                    c=tb.cell(i,j);c.text=fmt(v);c.margin_left=c.margin_right=Inches(.07);c.margin_top=c.margin_bottom=Inches(.04)
                    c.vertical_anchor=MSO_ANCHOR.MIDDLE;c.fill.solid()
                    c.fill.fore_color.rgb=RGBColor.from_string(navy if i==0 else 'EFF3F6' if i%2 else 'FFFFFF')
                    for p in c.text_frame.paragraphs:
                        p.font.name='Microsoft JhengHei';p.font.size=Pt(16 if len(q.columns)<=4 else 13)
                        p.font.color.rgb=RGBColor.from_string('FFFFFF' if i==0 else navy);p.font.bold=i==0
                        p.alignment=PP_ALIGN.LEFT if j==0 else PP_ALIGN.CENTER
    sl=prs.slides.add_slide(prs.slide_layouts[6])
    txt(sl,.75,1.12,11.8,.83,'43CP PVF 綜合改善成效',34,bold=True)
    txt(sl,.75,2.07,11.8,.58,'Task 5｜試塗效率與塗層品質',22,gray)
    for i,(ph,(a,b)) in enumerate(zip(phases,windows)):
        txt(sl,.77,3.03+i*.5,11.7,.46,f'{ph}：{a:%Y/%m/%d} – {b:%Y/%m/%d}',19)
    txt(sl,.77,4.42,11.7,1.55,TASK5_NOTE,16,gray)
    fields=['實際已知試塗次數','歷史規則命中試塗','新增補列異常項次','試塗次數待確認案件',
            '可配對試塗次數','可配對停機 (min)','平均停機 (min/次)']
    summary=d['總覽'].set_index('改善階段').reindex(phases)[fields].T.reset_index().rename(columns={'index':'指標'})
    for ph in phases:
        summary[ph]=[('—' if pd.isna(v) else f'{v:.2f}' if name=='平均停機 (min/次)' else f'{v:g}') for name,v in zip(summary['指標'],summary[ph])]
    table('試塗效率｜改善前後',summary,'平均停機＝有效配對停機分鐘／有效配對實際試塗次數；補列異常不增加試塗或停機。')
    chart('面漆與底漆試塗負荷',task5_rate_fig(go,d['塗層率'],phases,'面漆／底漆｜異常相關試塗率',MAIN_COATS),
          '分母＝各期間全部已知試塗次數；同次同層只計一次，兩層可重疊。歷史補列歸面漆，非實際NG率。')
    chart('月別試塗次數與停機時間',task5_monthly_fig(go,monthly,phases),
          '藍柱＝實際試塗次數；橙柱＝總停機時間（min）；虛線＝各階段月均試塗次數。缺漏不補0。')
    for ph in phases:
        chart(ph+'｜異常 Pareto',task5_pareto_fig(go,d['Pareto'],ph),
              '分母＝當期異常項次總和；同次同異常只計一次。占比非NG率，補列依歷史規則。')
    for coat in MAIN_COATS:
        q=layer_items[layer_items['塗層'].eq(coat)]
        for suffix,fig in task5_compare_pages(go,q,phases,coat,'dumbbell'):
            chart(coat+'｜改善前後異常率對比'+suffix,fig,
                  '已知試塗為分母；空心點＝改善前，實心點＝改善後；綠線下降、紅線上升。相關率非NG率。')
        for suffix,fig in task5_compare_pages(go,q,phases,coat,'relative'):
            chart(coat+'｜各異常項目改善成效（%）'+suffix,fig,
                  '（改善前相關率－改善後相關率）／改善前相關率×100%；首期0%無法算相對變化；新項與不變見對比圖。')
        _,excluded=task5_comparison_data(q,phases)
        if not excluded.empty:table(coat+'｜無法比較項目',excluded,'無有效分母，不將缺少資料視為0%。')
    if focus is not None and focus['選定項目']:
        sl=slide('塗料品質改善｜搖變性專項分析')
        txt(sl,.72,1.22,11.86,.55,'本次分析選定項目',22,bold=True)
        txt(sl,.72,1.95,11.86,2.20,'、'.join(focus['選定項目']),18)
        txt(sl,.72,4.30,11.86,1.50,TASK5_FOCUS_NOTE,17,gray)
        if focus['異常明細'].empty:
            txt(sl,.72,5.84,11.86,.55,'選定項目無相關紀錄；不代表已驗證零缺陷。',16,gray)
        else:
            chart('搖變性相關｜面漆與底漆試塗率',
                  task5_rate_fig(go,focus['塗層率'],phases,'搖變性相關｜面漆／底漆試塗率',MAIN_COATS),
                  '分母＝各期全部已知試塗；同次同層只計一次。歷史補列規則不變；相關非根因證實。')
            for ph in phases:
                fig=task5_focus_pareto_fig(go,focus,ph)
                if fig is not None:
                    chart(ph+'｜搖變性相關異常 Pareto',fig,'以選定異常項次為分母重新計算占比；非試塗率。')
            for coat in MAIN_COATS:
                q=focus['分層率'][focus['分層率']['塗層'].eq(coat)]
                for kind,title,note in [
                    ('dumbbell','搖變性相關｜異常率對比','分母＝各期全部已知試塗；綠線下降、紅線上升。未記錄不代表零缺陷。'),
                    ('relative','搖變性相關｜改善成效（%）','正值下降、負值上升；改善前0%不計相對變化。')]:
                    for suffix,fig in task5_compare_pages(go,q,phases,coat+'｜搖變性相關',kind):
                        chart(coat+'｜'+title+suffix,fig,note)
    out=io.BytesIO();prs.save(out);return out.getvalue()


def task5_view(st,go,g,tq,phases,windows):
    st.header('Task 5｜一般＋多PASS 綜合改善成效')
    st.caption(TASK5_NOTE)
    if tq['逐次異常明細'].empty:
        st.info('期間內無已知試塗次數；請先於Task 1核對。'); return
    d=task5_data(g,tq,phases)
    summary=d['總覽']; key=d['重點率']; layers=d['塗層率']; rate=d['各項率']; p=d['Pareto']
    layer_items=task5_layer_item_rates(d,phases); monthly=task5_monthly_data(g,tq,phases)
    st.subheader('整體改善成效')
    # Transpose for compact, readable comparison rather than a wide data grid.
    fields=['實際已知試塗次數','一般訂單試塗','多PASS試塗','歷史規則命中試塗','新增補列異常項次',
            '試塗次數待確認案件','可配對試塗次數','可配對停機 (min)','平均停機 (min/次)']
    compact=summary.set_index('改善階段').reindex(phases)[fields].T
    compact=compact.reset_index().rename(columns={'index':'指標'})
    for ph in phases:
        compact[ph]=[('—' if pd.isna(v) else f'{v:.2f}' if field=='平均停機 (min/次)' else f'{v:g}')
                     for field,v in zip(compact['指標'],compact[ph])]
    st.dataframe(compact,hide_index=True,use_container_width=True)
    st.caption('總試塗分母＝一般訂單＋多PASS已知實際試塗次數；同次處理兩種缺陷，分母仍為1次。停機平均使用有效配對時間與試塗次數。')
    st.subheader('改善前後｜面漆與底漆試塗負荷')
    decision_show(st,task5_rate_fig(go,layers,phases,'面漆／底漆｜異常相關試塗率',MAIN_COATS),'t5_layer_rates')
    layer_compare=task5_compare(layers,phases).rename(columns={'異常項目':'塗層'})
    st.dataframe(layer_compare.round(2),hide_index=True,use_container_width=True)
    st.caption('各層分子＝該層相關的去重試塗次數；分母＝當期一般＋多PASS全部已知試塗次數。同次多項同層只計一次，兩層可重疊；背面底漆與未定位層別不納入本圖。相關率非實際NG率。新增歷史針孔、凹點補列歸面漆。')
    st.subheader('月別試塗次數與停機時間')
    decision_show(st,task5_monthly_fig(go,monthly,phases),'t5_monthly')
    st.caption('藍柱＝實際試塗次數；橙柱＝總停機時間（min）；虛線＝各階段月均試塗次數。缺漏不補0；補列不增加試塗次數或停機。')
    st.subheader('異常項目 Pareto｜改善前後')
    for ph in phases:
        decision_show(st,task5_pareto_fig(go,p,ph),'t5_pareto_'+ph)
    st.caption('Pareto分母為異常項次總和，不是試塗總次數；同一次可有不同項目，同項只計一次。各階段累積比例為100%。')
    st.subheader('各異常項目改善前後｜以實際試塗為分母')
    rank=rate.groupby('項目')['相關試塗率 (%)'].max().sort_values(ascending=False)
    items=list(TASK5_TARGETS)+[x for x in rank.index if x not in TASK5_TARGETS][:10]
    decision_show(st,task5_rate_fig(go,rate,phases,'各異常相關試塗率｜重點項目',items),'t5_item_rates')
    compare=task5_compare(rate,phases)
    st.dataframe(compare.round(2),hide_index=True,use_container_width=True)
    st.caption('圖固定保留針孔、凹點，其餘依兩期最高相關率選前10項；完整項目與相對下降見表。樣本量差異及歷史補列規則須納入判讀。')
    st.subheader('改善成效｜面漆與底漆各異常項目')
    coat=st.radio('分析塗層',MAIN_COATS,horizontal=True,key='t5_defect_coat')
    layer=layer_items[layer_items['塗層'].eq(coat)]
    st.markdown('#### 改善前後異常率對比圖')
    decision_show(st,task5_comparison_fig(go,layer,phases,coat,'dumbbell'),'t5_dumbbell')
    st.caption('空心點＝改善前、實心點＝改善後；綠線下降、紅線上升。N為各期全部已知試塗次數；相關試塗率非當次NG率。')
    st.markdown('#### 各異常項目改善成效（%）')
    decision_show(st,task5_comparison_fig(go,layer,phases,coat,'relative'),'t5_relative')
    st.caption('相對改善＝（改善前相關率－改善後相關率）／改善前相關率×100%。首期0%的新增項目不計相對改善；未記錄不等於零缺陷。')
    if not layer.empty:
        st.dataframe(task5_compare(layer,phases).round(2),hide_index=True,use_container_width=True)
    st.divider()
    focus=task5_focus_view(st,go,d,layer_items,phases)
    with st.expander('歷史補列核對與全部異常明細'):
        st.dataframe(d['異常明細'],hide_index=True,use_container_width=True,
            column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')})
        st.dataframe(rate.round(2),hide_index=True,use_container_width=True)
        st.caption('歷史規則命中但已有同項紀錄者不另增一筆；新增補列僅在Task 5分析塗層歸面漆，原始塗層仍為未指定。原試塗結果及訂單類型不變。')
    st.download_button('下載 Task 5 綜合改善分析 Excel',excel_bytes({
        '總覽':summary,'面漆底漆改善比較':layer_compare,'塗層試塗率':layers,'重點改善比較':task5_compare(key,phases),'各異常改善比較':compare,
        '各異常試塗率':rate,'分層異常試塗率':layer_items,'月別試塗與停機':monthly,'Pareto':p,'異常明細':d['異常明細'],
        '逐次試塗核對':d['試塗'],'統計規則':pd.DataFrame({'規則':[TASK5_NOTE,TASK5_FOCUS_NOTE]}),
        '搖變性選定項目':pd.DataFrame({'選定項目':focus['選定項目']}),
        '搖變性塗層率':focus['塗層率'] if focus['選定項目'] else focus['塗層率'].iloc[:0],
        '搖變性各項率':focus['各項率'],'搖變性分層率':focus['分層率'],
        '搖變性Pareto':focus['Pareto'],'搖變性明細':focus['異常明細']}),
        '43CP_PVF_Task5_綜合改善分析.xlsx',key='t5_excel')
    st.subheader('Task 5｜獨立分析報告輸出')
    st.caption('獨立PPT包含整體效率、面漆／底漆試塗負荷、月別完整趨勢、各期Pareto、兩層異常率及相對改善幅度，並附目前選定的搖變性專項分析。')
    sig=hashlib.sha256((APP_VERSION+str(windows)+summary.to_json(force_ascii=False)+layer_items.to_json(force_ascii=False)+
        monthly.to_json(force_ascii=False)+p.to_json(force_ascii=False)+layers.to_json(force_ascii=False)+str(focus['選定項目'])).encode()).hexdigest()
    if st.button('產生 Task 5 綜合改善 PPT',type='primary',key='t5_ppt_create'):
        try:
            with st.spinner('建立 Task 5 高解析PPT…'):
                st.session_state['pvf_task5_ppt']=(sig,task5_ppt_report(d,layer_items,monthly,phases,windows,focus=focus))
        except Exception as ex: st.error('Task 5 PPT產生失敗：'+str(ex))
    saved=st.session_state.get('pvf_task5_ppt')
    if saved and saved[0]==sig:
        st.download_button('下載 Task 5 PPT',saved[1],'43CP_PVF_Task5_綜合改善成效.pptx',
            mime='application/vnd.openxmlformats-officedocument.presentationml.presentation',type='primary',key='t5_ppt_download')


def main():
    import streamlit as st
    import plotly.graph_objects as go
    st.set_page_config(page_title='43CP PVF 試塗分析',layout='wide',initial_sidebar_state='expanded')
    st.markdown("<style>[data-testid='stMainBlockContainer'], .main .block-container {max-width: 100%; padding-left: 2rem; padding-right: 2rem;}</style>", unsafe_allow_html=True)
    st.title('43CP PVF｜試塗與生產品質改善分析')
    st.caption(f'{APP_VERSION}｜分析範圍：43CP PVF 試塗與生產備註；可獨立或合併分析兩種來源。')
    pages=['Task 1｜資料整理與確認','Task 2｜試塗效率改善分析','Task 3｜塗層品質改善分析','Task 4｜分析報告輸出','Task 5｜一般＋多PASS綜合改善成效']
    page=st.radio('功能導覽',pages,index=0,horizontal=True,key='task1_nav',label_visibility='collapsed')
    st.divider()
    with st.sidebar:
        st.header('原始資料上傳')
        upload=st.file_uploader('① 上傳試塗原始Excel',type=['xlsx','xls'],key='source_upload')
        production_upload=st.file_uploader('② 上傳生產備註 Excel（Time / Note）',type=['xlsx','xls'],key='production_upload')
    source='試塗資料'
    if page in [pages[0],pages[2]]:
        options=['試塗資料','生產備註'] if page==pages[0] else ['試塗＋生產綜合','試塗資料','生產備註']
        default='試塗＋生產綜合' if page==pages[2] and upload is not None and production_upload is not None else '生產備註' if upload is None and production_upload is not None else '試塗資料'
        source=st.radio('資料來源',options,index=options.index(default),horizontal=True,key='v22_source_'+page)
        if source=='試塗＋生產綜合' and (upload is None or production_upload is None):
            st.info('綜合分析請同時上傳試塗Excel與生產備註Excel。'); return
        if source=='生產備註':
            if production_upload is None: st.info('請上傳生產備註 Excel（Time、Note）。'); return
            datekey=hashlib.sha256((upload or production_upload).getvalue()).hexdigest()[:16]
            production_view(st,go,production_upload,page==pages[0],datekey)
            return
    if upload is None:
        st.info('請在左側上傳原始Excel，系統會自動篩選43CP PVF。')
        st.stop()
    raw=upload.getvalue(); fileid=hashlib.sha256(raw).hexdigest()[:16]
    @st.cache_data(show_spinner=False)
    def source_sheet(b,version): return choose_source_sheet(b)
    @st.cache_data(show_spinner=False)
    def load(b,s,version):
        df=pd.read_excel(io.BytesIO(b),sheet_name=s); e,t,l,c,a=parse_source(df,s,selected_pvf=False)
        excluded=e['面漆代碼'].fillna('').str.contains(r'(?<![A-Z0-9])TSBGPC8NQ(?![A-Z0-9])',regex=True,case=False)
        a['非PVF排除案件數']=int(excluded.sum()); e=e.loc[~excluded].copy(); ids=set(e['事件編號']); t=t[t['事件編號'].isin(ids)].copy(); l=l[l['事件編號'].isin(ids)].copy()
        a.update({'PVF試塗案件數':len(e),'PVF試塗來源紀錄筆數':len(l),'PVF自動合併紀錄筆數':max(0,len(l)-len(e)),'PVF待確認案件數':int(e['資料狀態'].eq('待確認').sum())})
        used=l['PVF判定依據'].fillna('').str.split(' / ')
        for label in list(a):
            if label.endswith('辨識筆數'): a[label]=int(used.map(lambda x:label[:-4] in x).sum())
        f,_=extract_faults(e,l,t); tags=f.groupby('事件編號')['異常內容'].agg(lambda x:' / '.join(dict.fromkeys(x)))
        e['原始群組標籤']=e['異常標籤']; e['異常標籤']=e['事件編號'].map(tags).fillna(''); return e,t,l,c,a
    try:
        with st.spinner('自動選取原始工作表及擷取PVF試塗紀錄…'):
            sheet=source_sheet(raw,APP_VERSION)
            events,details,links,candidates,audit=load(raw,sheet,APP_VERSION)
        source_mode='自動辨識PVF'
        st.sidebar.caption('資料工作表：'+sheet+'｜PVF自動辨識')
    except Exception as ex: st.error(f'讀取失敗：{ex}'); st.stop()
    if events.empty: st.warning('未找到PVF試塗候選事件。請檢查欄位或原始備註。'); st.stop()
    key=APP_VERSION+'_'+fileid+'_'+sheet
    keys=review_keys(events,links)
    remote=None; namespace='43cp-pvf'; config_error=''
    try:
        config=st.secrets.get('pvf_review',{})
    except Exception: config={}
    try:
        namespace=str(config.get('namespace','43cp-pvf'))
        if config.get('url') or config.get('service_role_key'):
            remote=ReviewRemote(str(config.get('url','')),str(config.get('service_role_key','')),namespace)
    except Exception: config_error='線上資料庫設定錯誤，請檢查 Secrets。'
    state=st.session_state.setdefault('pvf_review_store_v1',{})
    store=state.setdefault(namespace,{'records':{},'pending':{},'loaded':set(),'error':''})
    records=store['records']; pending_sync=store['pending']
    # With no configured remote, block edits until the browser confirms storage access.
    browser_ready=False; browser_failed=False
    if not remote:
        import uuid
        command=store.setdefault('browser_command',{'id':uuid.uuid4().hex})
        ack=browser_review_component(namespace,command)
        if not isinstance(ack,dict) or ack.get('id')!=command['id']:
            st.info('正在讀取／儲存瀏覽器人工確認紀錄，請勿重新整理。')
            st.stop()
        if ack.get('ok'):
            try:
                loaded=review_read_backup(json.dumps({'schema':REVIEW_SCHEMA,'namespace':namespace,'records':ack['records']},ensure_ascii=False).encode(),namespace)
                if store.get('browser_ack')!=command['id']:
                    records.clear(); records.update(loaded); pending_sync.clear()
                    store['browser_ack']=command['id']; store['error']=''
                    if command.get('updates'):
                        st.session_state['review_notice']=f'瀏覽器儲存成功（已讀回驗證）：{len(command["updates"])} 件。'
                    st.session_state.pop('dataset_key',None)
                    if command.get('updates'):
                        # Retire write commands after acknowledgement to prevent replay on iframe remount.
                        store['browser_command']={'id':uuid.uuid4().hex}; st.rerun()
                browser_ready=True
            except Exception:
                browser_failed=True; store['error']='瀏覽器確認紀錄格式錯誤，未覆蓋舊資料。'
        else:
            browser_failed=True; store['error']='瀏覽器儲存失敗／無法讀取。請勿重新整理，先下載備份或重試。'
        if browser_failed:
            st.error(store['error'])
            if pending_sync:
                st.download_button('下載尚未儲存的確認備份',review_backup(records,namespace),'PVF_人工確認紀錄.json',mime='application/json')
            if st.button('重試瀏覽器儲存／讀取'):
                store['browser_command']={'id':uuid.uuid4().hex,**({'updates':dict(pending_sync)} if pending_sync else {})}; st.rerun()
            st.warning('目前禁止人工修正，避免再次遺失。可檢查瀏覽器網站儲存權限。')
    existing=st.session_state.get('edited')
    new_dataset=st.session_state.get('dataset_key')!=key or not isinstance(existing,pd.DataFrame) or not set(events.columns).issubset(existing.columns)
    if new_dataset:
        if remote:
            store['loaded'].discard(key)
            try:
                loaded=remote.load(keys.values())
                for k in keys.values():
                    if k not in pending_sync: records.pop(k,None)
                records.update({k:v for k,v in loaded.items() if k not in pending_sync}); store['error']=''; store['loaded'].add(key)
            except Exception: store['error']='無法讀取線上確認紀錄；目前可能未套用歷史結果。'
        st.session_state['dataset_key']=key; st.session_state['edited']=review_apply(events,keys,records); st.session_state['editor_version']=0
        st.session_state.pop('v26_exports',None)
    def refresh_review():
        st.session_state['edited']=review_apply(events,keys,records); st.session_state['editor_version']+=1
        for k in ('word_report','excel_report','v26_exports'): st.session_state.pop(k,None)
    def sync_review():
        if not remote: return False
        if key not in store['loaded']:
            store['error']='尚未成功讀取線上紀錄，為避免覆蓋舊資料，請先重新讀取。'; return False
        try:
            remote.save(dict(pending_sync)); pending_sync.clear(); store['error']=''; return True
        except Exception: store['error']='線上儲存失敗；修正仍在本次工作階段，請下載備份或重試。'; return False
    def persist_updates(updates):
        records.update(updates); pending_sync.update(updates)
        if remote: return sync_review()
        if updates:
            import uuid
            store['browser_command']={'id':uuid.uuid4().hex,'updates':dict(pending_sync)}
        return False
    if config_error: st.warning(config_error)
    if store['error']: st.warning(store['error'])
    if remote and pending_sync: st.warning(f'尚有 {len(pending_sync)} 件人工確認未同步。')
    if not remote: st.sidebar.caption('人工確認：瀏覽器儲存（同裝置／同瀏覽器）' if browser_ready else '人工確認：儲存未就緒')
    else: st.sidebar.caption('人工確認：線上資料庫' + ('（待同步）' if pending_sync else ''))
    if page==pages[0]:
        st.header('Task 1｜資料整理與確認')
        view=st.radio('資料核對',['逐次資料核對','案件人工確認'],horizontal=True,key='t1_data_view')
        if view=='逐次資料核對':
            task1_data_view(st,normalize_edits(st.session_state['edited']),links,details,candidates,audit)
            return
        st.subheader('案件人工確認')
        st.caption('TSBGPC8NQ 為非PVF；排除於各Task及分析報告；原始Excel及既有人工確認儲存紀錄不變。')
        with st.expander('資料稽核與事件確認（建議先檢查）',expanded=True):
            cs=st.columns(4)
            for c,(label,val) in zip(cs,[('PVF試塗案件數',len(events)),('PVF來源紀錄筆數',len(links)),('PVF自動合併紀錄筆數',max(0,len(links)-len(events))),('PVF待確認案件數',audit['PVF待確認案件數'])]): c.metric(label,fmt(val))
            st.caption("僅顯示PVF試塗案件及其來源紀錄；PVF其他待核對紀錄不計入統計。含覆塗、試製或特殊核准者仍須確認。")
            st.info('分析工作表：'+sheet+'｜'+source_mode)
            st.caption('依PVF、PNB、批號及關聯紀錄自動辨識；符合單次或再試次數推定條件者自動納入次數KPI（保留判定依據）；合併及PASS變更需核對；交接時間不計入試塗停機。')
        active=sum(bool(records.get(k,{}).get('fields') or records.get(k,{}).get('confirmed')) for k in keys.values())
        st.caption(f'已套用人工確認／修正：{active} 件｜原始Excel不變。')
        if remote and key in store['loaded'] and not pending_sync:
            st.success('永久儲存已連線：直接修改下方表格並按儲存，下次載入相同來源時自動套用。')
        elif remote:
            st.warning('永久儲存尚未同步，請於進階管理重新讀取或重試同步。')
        elif browser_ready:
            st.success('瀏覽器儲存已就緒：修改後按儲存，確認成功後可F5或重新上傳原始Excel；同一瀏覽器自動還原。')
            st.caption('更換瀏覽器、裝置、App網址或清除網站資料可能無法還原；建議定期備份。')
        else:
            st.error('儲存未就緒，暫停人工修正。')
        if len(keys)<len(events): st.warning('部分來源紀錄無法唯一識別；不會自動儲存或套用，請核對原始資料。')
        if st.session_state.get('review_notice'):
            notice=st.session_state.pop('review_notice'); (st.success if notice.startswith(('永久儲存成功','瀏覽器儲存成功')) else st.info)(notice)
        edit=st.session_state['edited'].copy(); edit[DATE]=pd.to_datetime(edit[DATE],errors='coerce')
        statuses=['OK','NG','特採','特採待確認',UNKNOWN]
        cfg={'事件編號':st.column_config.TextColumn(disabled=True),'線別':st.column_config.TextColumn(disabled=True),'原始列號':st.column_config.TextColumn(disabled=True),REMARK:st.column_config.TextColumn(disabled=True,width='large'),'來源筆數':st.column_config.NumberColumn(disabled=True),'試塗次數':st.column_config.NumberColumn(min_value=1,step=1,format='%d'),'已知至少次數':st.column_config.NumberColumn(min_value=1,step=1,format='%d'),MIN:st.column_config.NumberColumn(min_value=0,format='%.2f'),'首次試塗結果':st.column_config.SelectboxColumn(options=statuses),'最終試塗結果':st.column_config.SelectboxColumn(options=statuses),'生產判定':st.column_config.SelectboxColumn(options=['可投產','不投產','退料','推定退料','暫緩投產','特採投產','特採待確認',UNKNOWN]),'最終結果判定依據':st.column_config.TextColumn(disabled=True,width='large'),'訂單類型':st.column_config.SelectboxColumn(options=[NORMAL,MULTI]),'資料狀態':st.column_config.SelectboxColumn(options=['已確認','待確認']),'主要異常':st.column_config.SelectboxColumn(options=[UNKNOWN,*REASONS.keys(),'其他']),'納入分析':st.column_config.CheckboxColumn(),'重複試塗':st.column_config.TextColumn(disabled=True)}
        cfg[DATE]=st.column_config.DatetimeColumn(disabled=True,format='YYYY-MM-DD'); cfg[REVIEW_STATUS]=st.column_config.TextColumn(disabled=True); cfg['人工確認']=st.column_config.CheckboxColumn(help='核對整筆結果後勾選；未勾選時只儲存有修改的欄位。')
        st.subheader('PVF 試塗次數已確認案件')
        st.caption('包含明確紀錄、合理推定與人工確認；待確認次數案件另列。兩表修正後按下方按鈕一次儲存。人工確認欄可勾選整筆已核對；異常標籤修正僅影響案件摘要，逐次異常圖仍依原始證據。')
        confirmed=edit[edit['試塗次數'].notna()].copy()
        pending=edit[edit['試塗次數'].isna()].copy()
        with st.form('edit_form_'+key+'_'+str(st.session_state['editor_version'])):
            st.caption(f'已確認次數：{len(confirmed)}件')
            edited_confirmed=st.data_editor(event_main_view(confirmed),column_order=[*EVENT_MAIN_COLUMNS,REVIEW_STATUS,'人工確認'],column_config=cfg,hide_index=True,height=390,num_rows='fixed',use_container_width=True,key='editor_known_'+key+'_'+str(st.session_state['editor_version']))
            st.subheader(f'試塗次數待確認案件（{len(pending)}件）')
            st.caption('請對照原始備註與判定依據；可直接填寫試塗次數，儲存後移至已確認表。其餘有效指標仍納入分析。')
            pending_view=unknown_count_view(pending)
            readonly=['已知至少次數','次數判定依據','原始列號',REMARK]
            edited_pending=st.data_editor(pending_view,column_order=[*EVENT_MAIN_COLUMNS,REVIEW_STATUS,'人工確認',*readonly],column_config={**cfg,'已知至少次數':st.column_config.NumberColumn(disabled=True),'次數判定依據':st.column_config.TextColumn(disabled=True,width='large')},hide_index=True,height=390,num_rows='fixed',use_container_width=True,key='editor_pending_'+key+'_'+str(st.session_state['editor_version']))
            saved=st.form_submit_button('儲存人工確認及修正',type='primary',disabled=bool((remote and key not in store['loaded']) or (not remote and not browser_ready)))
            st.caption('直接修改表格後按此按鈕；不需要另外上傳修正檔案。')
        if saved:
            merged=edit.set_index('事件編號',drop=False).copy()
            for supplied in [edited_confirmed,edited_pending]:
                supplied=supplied.set_index('事件編號',drop=False)
                for c in [*REVIEW_FIELDS,'人工確認']:
                    if c in supplied.columns and c in merged.columns: merged.loc[supplied.index,c]=supplied[c]
            try:
                edited=normalize_edits(merged.reset_index(drop=True))
                updates,conflicts=review_changes(edit,edited,keys,records)
                ok=persist_updates(updates) if updates else False
                refresh_review()
                st.session_state['review_notice']=(f'永久儲存成功：{len(updates)} 件，下次載入時自動套用。' if ok else (f'線上儲存失敗：{len(updates)} 件，請重試或下載備份，勿重新整理。' if remote else f'已提交 {len(updates)} 件，等待儲存確認；請勿重新整理。') if updates else '無新增修正。')+(' 無法唯一識別，未儲存：'+', '.join(conflicts) if conflicts else '')
                st.rerun()
            except ValueError as ex: st.error(str(ex))
        with st.expander('進階管理｜連線、備份與還原（選用）',expanded=False):
            st.caption('正常使用不需匯入JSON。同一瀏覽器會自動保留；備份供換裝置或清除網站資料時使用。')
            if remote:
                if st.button('重新讀取線上確認紀錄'):
                    try:
                        loaded=remote.load(keys.values())
                        for k in keys.values():
                            if k not in pending_sync: records.pop(k,None)
                        records.update({k:v for k,v in loaded.items() if k not in pending_sync}); store['error']=''; store['loaded'].add(key); refresh_review(); st.rerun()
                    except Exception: st.error('讀取失敗；保留本次資料。')
                if pending_sync and st.button('重試同步人工確認紀錄'):
                    if sync_review(): st.session_state['review_notice']='永久儲存成功：待同步紀錄已儲存。'
                    st.rerun()
            else:
                st.caption('管理員設定：請參考專案 README、supabase_setup.sql 與 secrets.example.toml。')
            backup=st.file_uploader('匯入歷史人工確認備份（JSON，選用）',type=['json'],key='review_backup_upload_'+key)
            if backup is not None and st.button('套用備份（同來源紀錄）',disabled=bool((remote and key not in store['loaded']) or (not remote and not browser_ready))):
                try:
                    imported=review_read_backup(backup.getvalue(),namespace)
                    applicable={k:v for k,v in imported.items() if k in set(keys.values()) and (k not in records or v.get('updated_at','')>records[k].get('updated_at',''))}
                    ok=persist_updates(applicable); refresh_review(); st.session_state['review_notice']=f'已匯入 {len(applicable)} 件；'+('已永久儲存。' if ok else '等待瀏覽器儲存確認。')+' 未匹配或較舊紀錄不覆蓋。'; st.rerun()
                except Exception as ex: st.error('備份匯入失敗：'+str(ex))
            st.download_button('下載人工確認備份 JSON',review_backup(records,namespace),'PVF_人工確認紀錄.json',mime='application/json')
        with st.expander('完整稽核與原始紀錄（需要時查看）',expanded=False):
            ed=normalize_edits(st.session_state['edited']);
            cov=metrics(ed); st.dataframe(pd.DataFrame([{'資料項目':'試塗次數','有效件數':cov['試塗次數確認件數']},{'資料項目':'首次結果','有效件數':cov['首次結果確認件數']},{'資料項目':'最終結果','有效件數':cov['最終結果確認件數']},{'資料項目':'退料判定','有效件數':cov['退料判定確認件數']},{'資料項目':'重複試塗','有效件數':cov['重複試塗確認件數']},{'資料項目':'停機時間','有效件數':cov['有效停機紀錄件數']}]).assign(總案件=len(ed)),hide_index=True)
            tabs=st.tabs(['完整案件稽核','PVF來源紀錄','PVF逐次紀錄（擷取證據）','PVF待核對試塗紀錄','PVF辨識統計'])
            for tab,table in zip(tabs,[ed,links,details,candidates,pd.DataFrame([audit])]):
                with tab: st.dataframe(table,use_container_width=True,hide_index=True,column_config={DATE:st.column_config.DatetimeColumn(format='YYYY-MM-DD')} if DATE in table.columns else None)
        ed=normalize_edits(st.session_state['edited'])
        st.download_button('下載案件核對 Excel',excel_bytes({**event_export_tables(ed),'原始試塗明細':details,'來源紀錄':links,'PVF待核對':candidates}),'PVF_案件核對.xlsx')
        with st.expander('還原自動擷取結果（清除本次資料人工修正）'):
            reset=st.checkbox('確認清除本次資料的已儲存人工確認紀錄')
            if st.button('清除並還原',disabled=not reset or bool((remote and key not in store['loaded']) or (not remote and not browser_ready))):
                updates={k:{'fields':{},'confirmed':False,'updated_at':dt.datetime.now(dt.timezone.utc).isoformat()} for k in keys.values() if k in records}
                persist_updates(updates); refresh_review(); st.rerun()

        return
    ed=normalize_edits(st.session_state['edited'])
    ed=ed[ed['納入分析'].fillna(False)&ed[DATE].notna()].copy()
    ed=ed[~ed['面漆代碼'].fillna('').str.contains(r'(?<![A-Z0-9])TSBGPC8NQ(?![A-Z0-9])',regex=True,case=False)].copy()
    if ed.empty: st.warning('無納入分析的PVF紀錄。'); return
    lo,hi=ed[DATE].min().date(),ed[DATE].max().date()
    report=page==pages[3]
    task5=page==pages[4]
    combined=report or (page==pages[2] and source=='試塗＋生產綜合')
    prod_audit=prod_faults=None
    if combined and not report and production_upload is not None:
        @st.cache_data(show_spinner=False)
        def combined_prod_load(raw,version):
            sheet,d=read_production_notes(raw); a,h=production_notes_extract(d); return sheet,a,h
        try:
            prod_sheet,prod_audit,prod_faults=combined_prod_load(production_upload.getvalue(),APP_VERSION)
            valid=prod_audit[DATE].dropna()
            if valid.empty: st.warning('生產備註無有效日期。'); return
            lo=min(lo,valid.min().date()); hi=max(hi,valid.max().date())
            st.sidebar.caption('生產備註工作表：'+prod_sheet)
        except Exception as ex: st.error(f'生產備註讀取失敗：{ex}'); return
    with st.sidebar:
        st.header('分析條件')
        typ=TASK5_SCOPE if task5 else NORMAL if report else ('全部訂單' if combined else st.radio('訂單類型',[NORMAL,MULTI],horizontal=True,key='task1_order_type'))
        if task5:
            st.caption('一般訂單＋多PASS全部納入；歷史補列截止日固定為2024/08/30（含）。')
            mode='兩階段'
            defaults=task5_default_windows(lo,hi)
        else:
            mode=st.radio('改善階段',['兩階段','三階段'],horizontal=True,key='task1_phase_mode')
            defaults=default_phase_windows(lo,hi,mode)
        phases=[A,B] if mode=='兩階段' else [A,'第一階段改善後','第二階段改善後']
        windows=[]
        for i,(phase,w) in enumerate(zip(phases,defaults)):
            st.markdown('**'+phase+'**')
            c1,c2=st.columns(2)
            prefix='t5' if task5 else 't1'
            start=c1.text_input('開始日期',w[0].strftime('%Y/%m/%d'),key=f'{prefix}_start_{fileid}_{mode}_{i}')
            end=c2.text_input('結束日期',w[1].strftime('%Y/%m/%d'),key=f'{prefix}_end_{fileid}_{mode}_{i}')
            try: windows.append((manual_date(start),manual_date(end)))
            except (ValueError,OverflowError): windows.append((None,None))
        tops=primers=passes=[]
        if not (combined or task5):
            with st.expander('篩選色號／工序'):
                tops=st.multiselect('面漆代碼',sorted(set(ed['面漆代碼'].fillna(''))-{''}))
                primers=st.multiselect('正面底漆代碼',sorted(set(ed['底漆代碼'].fillna(''))-{''}))
                passes=st.multiselect('PASS類別',sorted(ed.loc[ed['訂單類型'].eq(typ),'PASS類別'].dropna().unique()))
    if not all(w[0] and w[1] and w[0]<=w[1] for w in windows) or not all(windows[i][1]<windows[i+1][0] for i in range(len(windows)-1)):
        st.error('請輸入正確日期（YYYY/MM/DD），各改善期間不得重疊。'); return
    g=ed[ed['訂單類型'].isin([NORMAL,MULTI])].copy() if task5 else ed.copy() if combined and not report else ed[ed['訂單類型'].eq(typ)].copy()
    if tops: g=g[g['面漆代碼'].isin(tops)]
    if primers: g=g[g['底漆代碼'].isin(primers)]
    if passes: g=g[g['PASS類別'].isin(passes)]
    g['改善階段']='未選期間'
    for phase,(start,end) in zip(phases,windows):
        g.loc[g[DATE].between(pd.Timestamp(start),pd.Timestamp(end)),'改善階段']=phase
    g=g[g['改善階段'].isin(phases)].copy()
    st.caption(typ+'｜'+'；'.join(f'{p}：{a:%Y/%m/%d}–{b:%Y/%m/%d}' for p,(a,b) in zip(phases,windows)))
    if g.empty and not combined: st.info('選定期間內無符合條件的PVF試塗資料。'); return
    ll=links[links['事件編號'].isin(g['事件編號'])]
    dd=details[details['事件編號'].isin(g['事件編號'])]
    @st.cache_data(show_spinner=False)
    def prepare_trials(events,source,observations,ph,version):
        ledger=trial_ledger(events,observations,source)
        faults,_=extract_faults(events,source,observations)
        return trial_quality_analysis(events,ledger,faults,ph,extract_trial_adjustments(events,source))
    with st.spinner('擷取逐次試塗結果、異常及塗層…'):
        if g.empty and combined:
            tq={'逐次異常明細':pd.DataFrame(columns=TRIAL_KEY+[DATE,'試塗結果']), '已定位異常來源':pd.DataFrame(columns=FAULT_COLUMNS+['改善階段'])}
        else: tq=prepare_trials(g,ll,dd,phases,APP_VERSION)
    if page==pages[1]:
        task2_view(st,go,g,tq,phases,coating_efficiency(g,tq,phases))
    elif page==pages[2]:
        if combined: combined_view(st,go,tq,prod_faults,prod_audit,phases,windows)
        else: task3_view(st,go,tq,phases,coating_quality(tq,phases))
    elif page==pages[3]:
        report_view(st,g,tq,phases,windows,prod_faults)
    elif task5:
        task5_view(st,go,g,tq,phases,windows)


if __name__=='__main__': main()

