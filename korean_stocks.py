import os
os.environ["PYTHONUTF8"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"

import streamlit as st
import yfinance as yf
import pandas as pd
import plotly.graph_objects as go
from openai import OpenAI
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime

st.set_page_config(
    page_title="국내 주식 대시보드",
    page_icon="📈",
    layout="wide",
)

# 국내 주식 10개 (KOSPI/KOSDAQ 대표 종목)
STOCKS = {
    "삼성전자": "005930.KS",
    "SK하이닉스": "000660.KS",
    "LG에너지솔루션": "373220.KS",
    "삼성바이오로직스": "207940.KS",
    "현대차": "005380.KS",
    "POSCO홀딩스": "005490.KS",
    "카카오": "035720.KS",
    "NAVER": "035420.KS",
    "기아": "000270.KS",
    "셀트리온": "068270.KS",
}

PERIOD_OPTIONS = {
    "1개월": "1mo",
    "3개월": "3mo",
    "6개월": "6mo",
    "1년": "1y",
    "2년": "2y",
}

st.title("📈 국내 주식 대시보드")
st.caption("yfinance 기반 KOSPI 주요 종목 실시간 데이터")

# ── 사이드바 ──────────────────────────────────────────────
st.sidebar.header("설정")

# OpenAI API Key 입력
st.sidebar.subheader("🤖 AI 챗봇 설정")
api_key_input = st.sidebar.text_input(
    "OpenAI API Key",
    type="password",
    placeholder="sk-...",
    help="gpt-4o-mini 챗봇 사용 시 필요합니다.",
)

st.sidebar.divider()

# 이메일 설정
st.sidebar.subheader("📧 이메일 보고서 설정")
smtp_sender    = st.sidebar.text_input("발신자 Gmail 주소", placeholder="example@gmail.com")
smtp_password  = st.sidebar.text_input("Gmail 앱 비밀번호", type="password", placeholder="xxxx xxxx xxxx xxxx",
                                        help="Google 계정 > 보안 > 앱 비밀번호에서 생성")
smtp_receiver  = st.sidebar.text_input("수신자 이메일 주소", placeholder="receiver@example.com")

st.sidebar.divider()
selected_period_label = st.sidebar.selectbox("기간 선택", list(PERIOD_OPTIONS.keys()), index=2)
period = PERIOD_OPTIONS[selected_period_label]

selected_stocks = st.sidebar.multiselect(
    "종목 선택",
    list(STOCKS.keys()),
    default=list(STOCKS.keys()),
)

chart_type = st.sidebar.radio("차트 유형", ["캔들 차트", "라인 차트"])

if not selected_stocks:
    st.warning("종목을 최소 1개 이상 선택해주세요.")
    st.stop()

# ── 데이터 로드 ───────────────────────────────────────────
@st.cache_data(ttl=300)
def load_stock_data(tickers: dict, period: str):
    data = {}
    for name, ticker in tickers.items():
        try:
            df = yf.download(ticker, period=period, progress=False, auto_adjust=True)
            if not df.empty:
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                data[name] = df
        except Exception:
            pass
    return data

with st.spinner("주식 데이터를 불러오는 중..."):
    filtered_tickers = {k: STOCKS[k] for k in selected_stocks}
    stock_data = load_stock_data(filtered_tickers, period)

# ── 주식 요약 컨텍스트 생성 (챗봇용) ──────────────────────
def build_stock_context(stock_data: dict, period_label: str) -> str:
    lines = [f"아래는 현재 대시보드에 표시된 국내 주식 데이터 요약입니다. 조회 기간: {period_label}\n"]
    for name, df in stock_data.items():
        if df.empty or len(df) < 2:
            continue
        close = df["Close"].squeeze()
        current = float(close.iloc[-1])
        prev    = float(close.iloc[-2])
        high    = float(close.max())
        low     = float(close.min())
        ret     = (current - float(close.iloc[0])) / float(close.iloc[0]) * 100
        chg     = (current - prev) / prev * 100
        vol_avg = float(df["Volume"].squeeze().tail(20).mean())
        ma20    = float(close.tail(20).mean())
        lines.append(
            f"[{name}] 현재가: {current:,.0f}원 | 전일대비: {chg:+.2f}% | "
            f"기간수익률: {ret:+.2f}% | 20일이평: {ma20:,.0f}원 | "
            f"기간최고: {high:,.0f}원 | 기간최저: {low:,.0f}원 | "
            f"20일평균거래량: {vol_avg:,.0f}주"
        )
    return "\n".join(lines).encode("utf-8", errors="ignore").decode("utf-8")

# ── 현재가 요약 카드 ──────────────────────────────────────
st.subheader("종목 현황")
cols = st.columns(len(selected_stocks))

for i, name in enumerate(selected_stocks):
    if name not in stock_data:
        cols[i].error(f"{name}\n데이터 없음")
        continue
    df = stock_data[name]
    if len(df) < 2:
        continue

    current = float(df["Close"].squeeze().iloc[-1])
    prev    = float(df["Close"].squeeze().iloc[-2])
    change  = current - prev
    pct     = change / prev * 100
    arrow   = "▲" if change >= 0 else "▼"
    delta_str = f"{arrow} {abs(change):,.0f}원 ({abs(pct):.2f}%)"

    cols[i].metric(
        label=name,
        value=f"{current:,.0f}원",
        delta=delta_str,
        delta_color="normal" if change >= 0 else "inverse",
    )

st.divider()

# ── 개별 종목 상세 차트 ───────────────────────────────────
st.subheader("개별 종목 차트")
tab_names = [n for n in selected_stocks if n in stock_data]
tabs = st.tabs(tab_names)

for tab, name in zip(tabs, tab_names):
    df = stock_data[name]
    with tab:
        col1, col2 = st.columns([3, 1])
        with col1:
            if chart_type == "캔들 차트":
                fig = go.Figure(data=[
                    go.Candlestick(
                        x=df.index,
                        open=df["Open"].squeeze(),
                        high=df["High"].squeeze(),
                        low=df["Low"].squeeze(),
                        close=df["Close"].squeeze(),
                        name=name,
                        increasing_line_color="#ef5350",
                        decreasing_line_color="#1976d2",
                    )
                ])
            else:
                fig = go.Figure(data=[
                    go.Scatter(
                        x=df.index,
                        y=df["Close"].squeeze(),
                        mode="lines",
                        name=name,
                        line=dict(color="#ef5350", width=2),
                        fill="tozeroy",
                        fillcolor="rgba(239,83,80,0.08)",
                    )
                ])
            fig.update_layout(
                title=f"{name} ({selected_period_label})",
                xaxis_title="날짜",
                yaxis_title="주가 (원)",
                height=400,
                xaxis_rangeslider_visible=False,
                template="plotly_white",
            )
            st.plotly_chart(fig, use_container_width=True)

        with col2:
            st.markdown("**주요 지표**")
            close    = df["Close"].squeeze()
            high_52  = float(close.max())
            low_52   = float(close.min())
            avg_20   = float(close.tail(20).mean())
            vol_avg  = float(df["Volume"].squeeze().tail(20).mean())

            st.metric("52주 최고가", f"{high_52:,.0f}원")
            st.metric("52주 최저가", f"{low_52:,.0f}원")
            st.metric("20일 이평선", f"{avg_20:,.0f}원")
            st.metric("20일 평균 거래량", f"{vol_avg:,.0f}주")

            st.markdown("**기간 수익률**")
            first = float(close.iloc[0])
            last  = float(close.iloc[-1])
            total_return = (last - first) / first * 100
            color_txt = "🔴" if total_return >= 0 else "🔵"
            st.markdown(f"### {color_txt} {total_return:+.2f}%")

st.divider()

# ── 수익률 비교 바 차트 ───────────────────────────────────
st.subheader(f"종목별 기간 수익률 비교 ({selected_period_label})")
returns = []
for name in selected_stocks:
    if name not in stock_data:
        continue
    close = stock_data[name]["Close"].squeeze()
    ret = (float(close.iloc[-1]) - float(close.iloc[0])) / float(close.iloc[0]) * 100
    returns.append({"종목": name, "수익률(%)": ret})

if returns:
    df_ret = pd.DataFrame(returns).sort_values("수익률(%)", ascending=False)
    colors = ["#ef5350" if r >= 0 else "#1976d2" for r in df_ret["수익률(%)"]]
    fig_bar = go.Figure(go.Bar(
        x=df_ret["종목"],
        y=df_ret["수익률(%)"],
        marker_color=colors,
        text=[f"{v:+.2f}%" for v in df_ret["수익률(%)"]],
        textposition="outside",
    ))
    fig_bar.update_layout(
        yaxis_title="수익률 (%)",
        height=380,
        template="plotly_white",
        showlegend=False,
    )
    st.plotly_chart(fig_bar, use_container_width=True)

st.divider()

# ── 정규화 주가 비교 ──────────────────────────────────────
st.subheader("종목별 정규화 주가 비교 (시작일 = 100)")
fig_norm = go.Figure()
for name in selected_stocks:
    if name not in stock_data:
        continue
    close = stock_data[name]["Close"].squeeze()
    normalized = close / float(close.iloc[0]) * 100
    fig_norm.add_trace(go.Scatter(x=normalized.index, y=normalized, mode="lines", name=name))
fig_norm.update_layout(
    yaxis_title="정규화 주가",
    height=420,
    template="plotly_white",
    hovermode="x unified",
)
st.plotly_chart(fig_norm, use_container_width=True)

st.divider()

# ── 기업 뉴스 ────────────────────────────────────────────
st.subheader("📰 기업 관련 뉴스")

@st.cache_data(ttl=600)
def load_news(ticker_map: dict) -> dict:
    result = {}
    for name, ticker in ticker_map.items():
        try:
            t = yf.Ticker(ticker)
            raw = t.news or []
            articles = []
            for item in raw:
                c = item.get("content", {})
                title = c.get("title", "").strip()
                url   = (c.get("canonicalUrl") or c.get("clickThroughUrl") or {}).get("url", "")
                pub   = c.get("pubDate", "")[:10]
                src   = (c.get("provider") or {}).get("displayName", "")
                thumb = (c.get("thumbnail") or {}).get("originalUrl", "")
                desc  = c.get("summary") or c.get("description") or ""
                if title and url:
                    articles.append({
                        "title": title,
                        "url": url,
                        "date": pub,
                        "source": src,
                        "thumb": thumb,
                        "desc": desc,
                    })
            result[name] = articles
        except Exception:
            result[name] = []
    return result

news_ticker_map = {k: STOCKS[k] for k in selected_stocks}

news_stock = st.selectbox(
    "뉴스 볼 종목 선택",
    list(selected_stocks),
    key="news_stock_select",
)

with st.spinner(f"{news_stock} 뉴스를 불러오는 중..."):
    all_news = load_news(news_ticker_map)

articles = all_news.get(news_stock, [])

if not articles:
    st.info(f"{news_stock} 관련 뉴스를 불러오지 못했습니다.")
else:
    st.caption(f"총 {len(articles)}건 | Yahoo Finance 제공 | 10분마다 갱신")
    for art in articles:
        with st.container():
            c1, c2 = st.columns([1, 5])
            with c1:
                if art["thumb"]:
                    st.image(art["thumb"], width=110)
                else:
                    st.markdown("🗞️")
            with c2:
                st.markdown(f"**[{art['title']}]({art['url']})**")
                meta = []
                if art["date"]:   meta.append(art["date"])
                if art["source"]: meta.append(art["source"])
                st.caption(" · ".join(meta))
                if art["desc"]:
                    st.markdown(f"<small>{art['desc'][:200]}{'...' if len(art['desc'])>200 else ''}</small>", unsafe_allow_html=True)
            st.divider()

# ── 원시 데이터 테이블 ────────────────────────────────────
with st.expander("원시 데이터 보기"):
    stock_choice = st.selectbox("종목 선택", [n for n in selected_stocks if n in stock_data])
    if stock_choice:
        df_show = stock_data[stock_choice].copy()
        df_show.index = df_show.index.strftime("%Y-%m-%d")
        df_show.columns = [str(c[0]) if isinstance(c, tuple) else str(c) for c in df_show.columns]
        st.dataframe(df_show.tail(30).iloc[::-1], use_container_width=True)

st.divider()

# ── AI 챗봇 ──────────────────────────────────────────────
st.subheader("🤖 AI 주식 챗봇 (gpt-4o-mini)")

if not api_key_input:
    st.info("사이드바에서 OpenAI API Key를 입력하면 챗봇을 사용할 수 있습니다.")
else:
    # 채팅 히스토리 초기화
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    # 주식 데이터 컨텍스트
    stock_context = build_stock_context(stock_data, selected_period_label)

    SYSTEM_PROMPT = (
        "당신은 국내 주식 전문 AI 어시스턴트입니다.\n"
        "사용자가 보고 있는 대시보드의 실시간 주식 데이터를 기반으로 질문에 답변해주세요.\n"
        "수치는 정확하게 인용하고, 투자는 본인 책임임을 안내하세요.\n\n"
        + stock_context
    )

    # 이전 대화 출력
    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    # 사용자 입력
    if user_input := st.chat_input("주식 데이터에 대해 질문해보세요. 예) 삼성전자 수익률이 어때?"):
        st.session_state.chat_history.append({"role": "user", "content": user_input})
        with st.chat_message("user"):
            st.markdown(user_input)

        with st.chat_message("assistant"):
            with st.spinner("답변 생성 중..."):
                try:
                    client = OpenAI(api_key=api_key_input)

                    def safe(text: str) -> str:
                        # ASCII 범위 밖 문자를 \uXXXX 이스케이프 없이 유지하되
                        # 인코딩 오류 원인인 surrogate 등만 제거
                        return text.encode("utf-8", errors="replace").decode("utf-8")

                    messages = [{"role": "system", "content": safe(SYSTEM_PROMPT)}]
                    messages += [
                        {"role": m["role"], "content": safe(m["content"])}
                        for m in st.session_state.chat_history[-20:]
                    ]

                    response = client.chat.completions.create(
                        model="gpt-4o-mini",
                        messages=messages,
                        temperature=0.7,
                        max_tokens=1024,
                    )
                    answer = response.choices[0].message.content
                    st.markdown(answer)
                    st.session_state.chat_history.append({"role": "assistant", "content": answer})
                except Exception as e:
                    err = str(e)
                    st.error(f"오류 발생: {err}")

    # 대화 초기화 버튼
    if st.session_state.get("chat_history"):
        if st.button("대화 초기화"):
            st.session_state.chat_history = []
            st.rerun()

st.divider()

# ── 이메일 보고서 발송 ────────────────────────────────────
st.subheader("📧 주식 보고서 이메일 발송")

def build_html_report(stock_data: dict, all_news: dict, period_label: str) -> str:
    now = datetime.now().strftime("%Y년 %m월 %d일 %H:%M")

    # 주식 테이블 행 생성
    rows = ""
    for name, df in stock_data.items():
        if df.empty or len(df) < 2:
            continue
        close   = df["Close"].squeeze()
        current = float(close.iloc[-1])
        prev    = float(close.iloc[-2])
        chg_pct = (current - prev) / prev * 100
        ret_pct = (current - float(close.iloc[0])) / float(close.iloc[0]) * 100
        high    = float(close.max())
        low     = float(close.min())
        ma20    = float(close.tail(20).mean())
        chg_color  = "#c0392b" if chg_pct >= 0 else "#2980b9"
        ret_color  = "#c0392b" if ret_pct >= 0 else "#2980b9"
        rows += f"""
        <tr>
          <td style="padding:8px 12px;font-weight:bold;">{name}</td>
          <td style="padding:8px 12px;text-align:right;">{current:,.0f}원</td>
          <td style="padding:8px 12px;text-align:right;color:{chg_color};">{chg_pct:+.2f}%</td>
          <td style="padding:8px 12px;text-align:right;color:{ret_color};">{ret_pct:+.2f}%</td>
          <td style="padding:8px 12px;text-align:right;">{ma20:,.0f}원</td>
          <td style="padding:8px 12px;text-align:right;">{high:,.0f}원</td>
          <td style="padding:8px 12px;text-align:right;">{low:,.0f}원</td>
        </tr>"""

    # 뉴스 섹션 생성
    news_html = ""
    for name, articles in all_news.items():
        if not articles:
            continue
        items = ""
        for a in articles[:3]:
            items += f"""
            <li style="margin-bottom:8px;">
              <a href="{a['url']}" style="color:#2c3e50;font-weight:bold;text-decoration:none;">{a['title']}</a>
              <span style="color:#7f8c8d;font-size:12px;margin-left:8px;">{a['date']} · {a['source']}</span>
              {"<br><span style='color:#555;font-size:12px;'>" + a['desc'][:120] + "...</span>" if a['desc'] else ""}
            </li>"""
        news_html += f"""
        <h3 style="color:#2c3e50;border-left:4px solid #e74c3c;padding-left:10px;margin-top:24px;">{name}</h3>
        <ul style="list-style:none;padding:0;">{items}</ul>"""

    html = f"""
<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="font-family:'Apple SD Gothic Neo',Arial,sans-serif;background:#f5f6fa;margin:0;padding:20px;">
  <div style="max-width:800px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 2px 12px rgba(0,0,0,.1);">

    <!-- 헤더 -->
    <div style="background:linear-gradient(135deg,#c0392b,#e74c3c);padding:32px 40px;color:#fff;">
      <h1 style="margin:0;font-size:24px;">국내 주식 일일 보고서</h1>
      <p style="margin:8px 0 0;opacity:.85;font-size:14px;">조회 기간: {period_label} | 생성 시각: {now}</p>
    </div>

    <!-- 주가 현황 테이블 -->
    <div style="padding:32px 40px;">
      <h2 style="color:#2c3e50;margin-top:0;">종목별 주가 현황</h2>
      <div style="overflow-x:auto;">
        <table style="width:100%;border-collapse:collapse;font-size:14px;">
          <thead>
            <tr style="background:#f8f9fa;color:#555;">
              <th style="padding:10px 12px;text-align:left;border-bottom:2px solid #dee2e6;">종목</th>
              <th style="padding:10px 12px;text-align:right;border-bottom:2px solid #dee2e6;">현재가</th>
              <th style="padding:10px 12px;text-align:right;border-bottom:2px solid #dee2e6;">전일대비</th>
              <th style="padding:10px 12px;text-align:right;border-bottom:2px solid #dee2e6;">기간수익률</th>
              <th style="padding:10px 12px;text-align:right;border-bottom:2px solid #dee2e6;">20일 이평</th>
              <th style="padding:10px 12px;text-align:right;border-bottom:2px solid #dee2e6;">기간 최고</th>
              <th style="padding:10px 12px;text-align:right;border-bottom:2px solid #dee2e6;">기간 최저</th>
            </tr>
          </thead>
          <tbody>
            {rows}
          </tbody>
        </table>
      </div>
    </div>

    <!-- 뉴스 섹션 -->
    <div style="padding:0 40px 32px;">
      <h2 style="color:#2c3e50;">최신 관련 뉴스 (종목별 TOP 3)</h2>
      {news_html if news_html else "<p style='color:#888;'>수집된 뉴스가 없습니다.</p>"}
    </div>

    <!-- 푸터 -->
    <div style="background:#f8f9fa;padding:20px 40px;text-align:center;color:#aaa;font-size:12px;">
      본 보고서는 투자 참고용이며, 투자 결과에 대한 책임은 본인에게 있습니다.<br>
      데이터 출처: Yahoo Finance
    </div>
  </div>
</body>
</html>"""
    return html


def send_email(sender: str, password: str, receiver: str, subject: str, html_body: str) -> tuple[bool, str]:
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = sender
        msg["To"]      = receiver
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(sender, password)
            server.sendmail(sender, receiver, msg.as_bytes())
        return True, "발송 성공"
    except smtplib.SMTPAuthenticationError:
        return False, "인증 실패: Gmail 앱 비밀번호를 확인해주세요."
    except smtplib.SMTPException as e:
        return False, f"SMTP 오류: {e}"
    except Exception as e:
        return False, f"오류: {e}"


# UI
if not smtp_sender or not smtp_password or not smtp_receiver:
    st.info("사이드바에서 발신자 Gmail, 앱 비밀번호, 수신자 이메일을 모두 입력하면 보고서를 발송할 수 있습니다.")
else:
    # 보고서 미리보기
    with st.expander("보고서 미리보기 (HTML)", expanded=False):
        preview_html = build_html_report(stock_data, all_news, selected_period_label)
        st.components.v1.html(preview_html, height=600, scrolling=True)

    col_a, col_b = st.columns([2, 1])
    with col_a:
        report_subject = st.text_input(
            "이메일 제목",
            value=f"[주식 보고서] {datetime.now().strftime('%Y-%m-%d')} 국내 주요 종목 현황",
        )
    with col_b:
        st.markdown("<br>", unsafe_allow_html=True)
        send_btn = st.button("📨 보고서 발송", type="primary", use_container_width=True)

    if send_btn:
        with st.spinner("이메일 발송 중..."):
            html_body = build_html_report(stock_data, all_news, selected_period_label)
            ok, msg   = send_email(smtp_sender, smtp_password, smtp_receiver, report_subject, html_body)
        if ok:
            st.success(f"보고서가 **{smtp_receiver}** 로 성공적으로 발송되었습니다!")
        else:
            st.error(msg)

st.caption("데이터 출처: Yahoo Finance | 5분마다 자동 갱신 | 투자 참고용으로만 활용하세요.")
