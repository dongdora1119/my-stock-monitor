import streamlit as st
import akshare as ak
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime
import concurrent.futures

# --- 1. 页面配置 & CSS ---
st.set_page_config(page_title="A股全景监控台 V8.10", layout="wide", page_icon="🐲")

st.markdown("""
<style>
    .stDataFrame td { font-size: 0.90rem; vertical-align: middle !important; }
    /* 情绪方框样式 */
    .trend-box-container { display: flex; gap: 10px; margin-bottom: 10px; align-items: center; }
    .trend-metric-box { padding: 8px 16px; border-radius: 6px; color: white; font-weight: bold; text-align: center; min-width: 80px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
    .box-red { background: linear-gradient(135deg, #ff6b6b, #ee5253); }
    .box-green { background: linear-gradient(135deg, #54a0ff, #2e86de); }
    .box-label { font-size: 0.8rem; opacity: 0.9; }
    .box-value { font-size: 1.4rem; }
</style>
""", unsafe_allow_html=True)

# --- 2. 数据获取函数 ---
@st.cache_data(ttl=60)
def get_market_spot():
    try:
        df = ak.stock_zh_a_spot_em()
        rename_map = {
            '代码':'Code', '名称':'Name', '最新价':'Price', '涨跌幅':'Change', 
            '成交量':'Volume', '成交额':'Amount', '量比':'VolRatio', '换手率':'Turnover'
        }
        df = df[list(rename_map.keys())].rename(columns=rename_map)
        cols_num = ['Price', 'Change', 'Volume', 'Amount', 'VolRatio', 'Turnover']
        for col in cols_num: 
            df[col] = pd.to_numeric(df[col], errors='coerce')
        return df.dropna(subset=['Price'])
    except: return pd.DataFrame()

@st.cache_data(ttl=300)
def get_index_history(days_buffer=100):
    try:
        df = ak.stock_zh_index_daily(symbol="sh000001")
        if 'close' in df.columns and 'change' not in df.columns: df['change'] = df['close'].pct_change() * 100
        df['Sentiment'] = (50 + df['change'].fillna(0) * 20).clip(0, 100)
        df['date'] = pd.to_datetime(df['date']).dt.date
        return df.tail(days_buffer) 
    except: return pd.DataFrame()

@st.cache_data(ttl=300)
def get_yesterday_zt_pool(date_str):
    try:
        date_param = date_str.replace("-", "")
        df = ak.stock_zt_pool_previous_em(date=date_param)
        if df is not None and not df.empty:
            rename_map = {'代码':'Code', '名称':'Name', '最新价':'Price_Y', '涨跌幅':'Change_Y', '成交额':'Amount_Y'}
            cols_to_use = [c for c in rename_map.keys() if c in df.columns]
            df = df[cols_to_use].rename(columns=rename_map)
            return df
        return pd.DataFrame()
    except: return pd.DataFrame()

@st.cache_data(ttl=300)
def get_sector_data():
    try:
        df = ak.stock_board_industry_name_em()
        df = df.rename(columns={'板块名称':'板块名称', '涨跌幅':'涨跌幅', '总成交额':'Amount'})
        df['涨跌幅'] = pd.to_numeric(df['涨跌幅'], errors='coerce')
        return df
    except: return pd.DataFrame()

@st.cache_data(ttl=3600)
def get_sector_trend(sector_name, days):
    try:
        df = ak.stock_board_industry_hist_em(symbol=sector_name, start_date="20240101", end_date="20251231", period="日k", adjust="qfq")
        df = df.rename(columns={'日期':'date', '收盘':'close', '涨跌幅':'change'})
        df['date'] = pd.to_datetime(df['date']).dt.date
        return df.tail(days + 5)
    except: return pd.DataFrame()

@st.cache_data(ttl=300)
def get_sector_constituents(sector_name, is_rising=True):
    try:
        df = ak.stock_board_industry_cons_em(symbol=sector_name)
        df = df.rename(columns={'代码':'Code', '名称':'Name', '涨跌幅':'Change', '成交额':'Amount', '最新价':'Price'})
        df['Change'] = pd.to_numeric(df['Change'], errors='coerce')
        df['Amount'] = pd.to_numeric(df['Amount'], errors='coerce')
        if is_rising: return df.sort_values('Change', ascending=False).head(20)
        else: return df.sort_values('Change', ascending=True).head(20)
    except: return pd.DataFrame()

# --- 3. 绘图与辅助函数 ---

def plot_distribution_bar(df):
    """绘制个股涨跌分布直方图"""
    if df.empty: return None
    bins = [-100, -10, -7, -5, -3, 0, 3, 5, 7, 10, 100]
    labels = ['<-10%', '-10~-7%', '-7~-5%', '-5~-3%', '-3~0%', '0~3%', '3~5%', '5~7%', '7~10%', '>10%']
    df['Range'] = pd.cut(df['Change'], bins=bins, labels=labels, right=False)
    counts = df['Range'].value_counts().reindex(labels).fillna(0).reset_index()
    counts.columns = ['Range', 'Count']
    colors = ['#006400', '#228B22', '#32CD32', '#90EE90', '#E0F2F1', '#FFEBEE', '#FFCDD2', '#E57373', '#D32F2F', '#B71C1C']
    fig = px.bar(counts, x='Range', y='Count', text='Count', title="📊 今日个股涨跌分布", color='Range', color_discrete_sequence=colors)
    fig.update_traces(textposition='outside')
    fig.update_layout(height=300, margin=dict(l=10, r=10, t=40, b=10), xaxis_title=None, yaxis_title="家数", showlegend=False, plot_bgcolor='rgba(0,0,0,0)')
    return fig

def render_trend_boxes(df_segment):
    if df_segment.empty or len(df_segment) < 2: return
    diffs = df_segment['Sentiment'].diff().dropna()
    up_days = len(diffs[diffs > 0])
    down_days = len(diffs[diffs <= 0])
    st.markdown(f"""
    <div class="trend-box-container">
        <div class="trend-metric-box box-red"><div class="box-label">🔥 升温天数</div><div class="box-value">{up_days}</div></div>
        <div class="trend-metric-box box-green"><div class="box-label">❄️ 降温天数</div><div class="box-value">{down_days}</div></div>
    </div>
    """, unsafe_allow_html=True)

def plot_sentiment_trend_simple(df_segment):
    if df_segment.empty: return None
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df_segment['date'], y=df_segment['Sentiment'], mode='lines+markers', line=dict(color='#888', width=2), marker=dict(size=8, color=['#d62728' if v>=50 else '#2ca02c' for v in df_segment['Sentiment']])))
    fig.add_hline(y=50, line_dash="dash", line_color="#ff69b4", opacity=0.5)
    fig.update_layout(height=200, margin=dict(l=0, r=0, t=10, b=20), xaxis=dict(showgrid=False, type='category'), yaxis=dict(range=[0, 100], showgrid=True, tickvals=[20, 50, 80]), hovermode="x unified")
    return fig

def plot_trend_overlay(sector_df, index_df, sec_name, days):
    if sector_df.empty or index_df.empty: return None
    common_dates = list(set(sector_df['date']) & set(index_df['date']))
    common_dates.sort()
    sec_data = sector_df[sector_df['date'].isin(common_dates)].sort_values('date')
    idx_data = index_df[index_df['date'].isin(common_dates)].sort_values('date')
    if sec_data.empty: return None
    sec_start = sec_data['close'].iloc[0]
    idx_start = idx_data['close'].iloc[0]
    if sec_start == 0 or idx_start == 0: return None
    sec_data['norm'] = (sec_data['close'] / sec_start - 1) * 100
    idx_data['norm'] = (idx_data['close'] / idx_start - 1) * 100
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=sec_data['date'], y=sec_data['norm'], name=f"{sec_name}", line=dict(color='#d62728', width=3)))
    fig.add_trace(go.Scatter(x=idx_data['date'], y=idx_data['norm'], name="大盘指数", line=dict(color='#888888', width=1, dash='dot')))
    fig.update_layout(title="趋势强弱对比 (归一化%)", height=300, margin=dict(l=0,r=0,t=30,b=0), hovermode="x unified")
    return fig

def plot_stock_treemap(df):
    if df.empty: return None
    df['color_val'] = df['Change'].clip(-10, 10)
    fig = px.treemap(df, path=['Name'], values='Amount', color='Change',
                     color_continuous_scale=['#006400', '#f4f4f4', '#ff0000'],
                     color_continuous_midpoint=0,
                     hover_data=['Code', 'Change', 'Price'])
    fig.update_layout(height=300, margin=dict(l=0,r=0,t=0,b=0))
    return fig

def apply_colorful_style(df, change_cols=[], vol_cols=[], ratio_cols=[]):
    style = df.style
    format_dict = {c: '{:+.2f}%' for c in change_cols}
    format_dict.update({c: '{:,.0f}' for c in vol_cols})
    format_dict.update({c: '{:.2f}' for c in ratio_cols})
    if 'Price' in df.columns: format_dict['Price'] = '{:.2f}'
    style = style.format(format_dict)
    for c in change_cols:
        if c in df.columns: style = style.background_gradient(subset=[c], cmap='RdYlGn_r', vmin=-10, vmax=10)
    return style

# --- 4. 主程序 ---
st.title("🐲 A股全景监控台 V8.10 (异动百强版)")
st.caption(f"更新: {datetime.now().strftime('%H:%M:%S')} | 特性: 异动精灵 Top 100 + 量比筛选 + 板块联动")

with st.spinner('🚀 正在聚合全维数据...'):
    with concurrent.futures.ThreadPoolExecutor() as executor:
        f1 = executor.submit(get_market_spot)
        f2 = executor.submit(get_index_history, 100)
        f3 = executor.submit(get_sector_data)
        
        df_market = f1.result()
        df_index = f2.result()
        df_sector = f3.result()
        
    df_yesterday_zt = pd.DataFrame()
    if not df_index.empty:
        latest_date = df_index['date'].iloc[-1]
        df_yesterday_zt = get_yesterday_zt_pool(str(latest_date))

if not df_market.empty:

    # ==========================================
    # ⚡ 侧边栏：异动精灵 (基于用户指定逻辑 Top 100)
    # ==========================================
    with st.sidebar:
        st.header("⚡ 异动精灵")
        st.info("筛选条件: 量比>2.5 & 涨幅>1%")
        if st.button("🔄 刷新异动"): st.rerun()
        
        # 核心筛选逻辑
        mask_active = (df_market['VolRatio'] > 2.5) & (df_market['Change'] > 1.0)
        # 按量比降序排列，扩容至 Top 100
        df_active = df_market[mask_active].sort_values('VolRatio', ascending=False).head(100)
        
        if not df_active.empty:
            st.markdown(f"**共发现 {len(df_market[mask_active])} 只异动股，Top 100:**")
            # 侧边栏表格展示
            cols_show = ['Name', 'Price', 'Change', 'VolRatio']
            st.dataframe(
                apply_colorful_style(df_active[cols_show], change_cols=['Change'], ratio_cols=['VolRatio']),
                use_container_width=True,
                hide_index=True,
                height=800 # 稍微增加高度以适应更多数据
            )
        else:
            st.warning("当前无满足条件的异动股")

    # ==========================================
    # 1. 市场全貌
    # ==========================================
    c1, c2, c3 = st.columns([1, 1, 2])
    with c1:
        st.markdown("#### 📊 涨跌概览")
        up = len(df_market[df_market['Change'] > 0])
        down = len(df_market[df_market['Change'] < 0])
        st.metric("🔴 上涨家数", up, delta=f"{up/(up+down):.0%}" if up+down>0 else None)
        st.metric("💚 下跌家数", down, delta_color="inverse")
    with c2:
        st.markdown("#### 🌡️ 情绪温度")
        curr_sent = df_index['Sentiment'].iloc[-1] if not df_index.empty else 50
        st.plotly_chart(go.Figure(go.Indicator(mode="gauge+number", value=curr_sent, gauge={'axis':{'range':[0,100]}, 'bar':{'color':"#d62728" if curr_sent>50 else "#2ca02c"}})).update_layout(height=150, margin=dict(t=20,b=20,l=20,r=20)), use_container_width=True)
    with c3:
        col_slide, col_title = st.columns([2, 1])
        with col_slide:
            lookback_days = st.select_slider("📅 回溯周期 (天)", options=[3, 5, 10, 15, 20, 30], value=10)
        if not df_index.empty:
            df_segment = df_index.tail(lookback_days)
            render_trend_boxes(df_segment)
            st.plotly_chart(plot_sentiment_trend_simple(df_segment), use_container_width=True)

    # 涨跌分布图
    st.plotly_chart(plot_distribution_bar(df_market), use_container_width=True)
    st.divider()

    # ==========================================
    # 2. 市场进化论 (Top 50 扩容)
    # ==========================================
    st.header("1. 🧬 市场进化论 (联动透视)")
    
    df_relay = pd.DataFrame()
    if not df_yesterday_zt.empty:
        df_relay = pd.merge(df_yesterday_zt[['Code', 'Name']], df_market[['Code', 'Price', 'Change', 'VolRatio']], on='Code', how='inner').sort_values('Change', ascending=False)

    col_evo_l, col_evo_r = st.columns(2)
    with col_evo_l:
        st.subheader("🚀 涨幅接力 (Top 50)")
        avg_prem = df_relay['Change'].mean() if not df_relay.empty else 0
        st.markdown(f"**🔥 龙头溢价:** <span style='color:{'red' if avg_prem>0 else 'green'}'>{avg_prem:+.2f}%</span>", unsafe_allow_html=True)
        if not df_relay.empty: 
            st.dataframe(apply_colorful_style(df_relay[['Code','Name','Price','Change','VolRatio']].head(50), change_cols=['Change']), use_container_width=True, hide_index=True, height=500)
        else: st.warning("数据等待中...")

    with col_evo_r:
        st.subheader("💰 核心成交 (Top 50)")
        st.markdown("**🔥 今日爆量 Top 50**")
        st.dataframe(apply_colorful_style(df_market.sort_values('Amount', ascending=False).head(50)[['Code','Name','Change','Amount','VolRatio']], change_cols=['Change'], vol_cols=['Amount']), use_container_width=True, hide_index=True, height=500)

    # ==========================================
    # 3. 板块龙虎榜 & 深度透视
    # ==========================================
    st.divider()
    st.header("2. 🏔️ 板块龙虎榜")
    
    if not df_sector.empty:
        col_up, col_down = st.columns(2)
        top10_up = df_sector.sort_values(by='涨跌幅', ascending=False).head(10)
        top10_down = df_sector.sort_values(by='涨跌幅', ascending=True).head(10)
        
        with col_up:
            fig_up = px.bar(top10_up, y='板块名称', x='涨跌幅', orientation='h', text='涨跌幅', title="🔥 领涨板块 Top 10", color='涨跌幅', color_continuous_scale=['#ffcccc', '#ff0000'])
            fig_up.update_layout(yaxis={'categoryorder':'total ascending'}, height=350, margin=dict(l=0,r=0,t=40,b=0))
            st.plotly_chart(fig_up, use_container_width=True)
            
        with col_down:
            fig_down = px.bar(top10_down, y='板块名称', x='涨跌幅', orientation='h', text='涨跌幅', title="🛡️ 领跌板块 Top 10", color='涨跌幅', color_continuous_scale=['#006400', '#90ee90'])
            fig_down.update_layout(yaxis={'categoryorder':'total descending'}, height=350, margin=dict(l=0,r=0,t=40,b=0))
            st.plotly_chart(fig_down, use_container_width=True)

        st.header(f"3. 🔍 深度透视 (Top 10 联动)")
        st.caption("注：此处严格对应上方 Top 10 榜单，点击展开查看K线与成分股。")
        
        tab1, tab2 = st.tabs(["🔥 领涨板块详情", "💚 领跌板块详情"])
        
        def render_sector_details(sector_list, is_rising):
            for i, row in sector_list.iterrows():
                sec_name = row['板块名称']
                change = row['涨跌幅']
                icon = "🔥" if is_rising else "💚"
                with st.expander(f"{icon} {sec_name} ({change}%)"):
                    c_chart, c_map = st.columns([1.5, 2])
                    with c_chart:
                        trend_df = get_sector_trend(sec_name, lookback_days)
                        if not trend_df.empty:
                            st.plotly_chart(plot_trend_overlay(trend_df, df_index, sec_name, lookback_days), use_container_width=True)
                        else: st.caption("暂无历史数据")
                    with c_map:
                        sub_df = get_sector_constituents(sec_name, is_rising)
                        if not sub_df.empty:
                            st.plotly_chart(plot_stock_treemap(sub_df), use_container_width=True)
                        else: st.caption("暂无成分股数据")

        with tab1: render_sector_details(top10_up.reset_index(drop=True), True)
        with tab2: render_sector_details(top10_down.reset_index(drop=True), False)
    else:
        st.warning("板块数据暂不可用")

else:
    st.error("无法获取实时数据，请检查网络或在交易时段运行。")