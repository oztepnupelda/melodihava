"""MelodiHava grafikleri: hava ve duyguya göre ortak renk paleti."""
import plotly.graph_objects as go
import streamlit as st

HAVA_RENK = {
    'Güneşli & Sıcak': '#FF7F9F',
    'Rüzgarlı & Fırtınalı': '#9D4EDD',
    'Yağmurlu & Puslu': '#6F8FD8',
    'Gece Yarısı & Yıldızlı': '#5A3D7A',
}
DUYGU_RENK = {
    'Neşeli & Coşkulu': '#FF8FB1',
    'Güçlü & Gaz Verici': '#D6336C',
    'Sakin & Huzurlu': '#B980E8',
    'Hüzünlü & Melankolik': '#7B8CDE',
}
YAZI = '#6B2148'
IZGARA = 'rgba(214,51,108,0.16)'
SEFFAF = 'rgba(0,0,0,0)'


def _rgba(hex_renk, a):
    r, g, b = (int(hex_renk[i:i + 2], 16) for i in (1, 3, 5))
    return f'rgba({r},{g},{b},{a})'


def _ciz(fig, yukseklik, key, **ayar):
    ayar.setdefault('margin', dict(l=10, r=10, t=10, b=10))
    fig.update_layout(height=yukseklik, paper_bgcolor=SEFFAF, plot_bgcolor=SEFFAF,
                      font=dict(family='Quicksand, sans-serif', color=YAZI, size=14), **ayar)
    st.plotly_chart(fig, use_container_width=True, theme=None, key=key,
                    config={'displayModeBar': False})


def _cubuk(etiketler, degerler, renkler, yazilar, key, ust=None):
    fig = go.Figure(go.Bar(
        x=degerler, y=etiketler, orientation='h',
        marker=dict(color=renkler, cornerradius=8),
        text=yazilar, textposition='outside', cliponaxis=False, hoverinfo='skip',
    ))
    fig.update_xaxes(visible=False, range=[0, ust or max(degerler, default=1) * 1.2])
    fig.update_yaxes(autorange='reversed', ticksuffix='  ', automargin=True)
    _ciz(fig, 48 * len(etiketler) + 20, key, bargap=0.35)


def olasilik_grafigi(olasiliklar, renkler, ikonlar, key):
    sirali = sorted(olasiliklar.items(), key=lambda x: -x[1])
    _cubuk([f"{ikonlar.get(k, '')} {k}" for k, _ in sirali],
           [float(v) for _, v in sirali],
           # kazanan tam renk, diğerleri soluk
           [_rgba(renkler.get(k, '#8B5CF6'), 1 if i == 0 else 0.35) for i, (k, _) in enumerate(sirali)],
           [f"%{round(v * 100)}" for _, v in sirali], key, ust=1.18)


def radar_grafigi(row, renk, key):
    tempo = min(1.0, max(0.0, (row['tempo'] - 50) / 140.0))
    r = [float(row[f]) for f in ['valence', 'energy', 'danceability', 'acousticness', 'instrumentalness']] + [tempo]
    t = ['Mutluluk', 'Enerji', 'Dans', 'Akustiklik', 'Enstrümantal', 'Tempo']
    fig = go.Figure(go.Scatterpolar(
        r=r + r[:1], theta=t + t[:1], fill='toself', fillcolor=_rgba(renk, 0.25),
        line=dict(color=renk, width=3, shape='spline', smoothing=0.6),
        marker=dict(size=8, color=renk),
        hovertemplate='%{theta}: %{r:.2f}<extra></extra>',
    ))
    _ciz(fig, 380, key, margin=dict(l=60, r=60, t=40, b=40), polar=dict(
        bgcolor='rgba(255,255,255,0.7)',
        radialaxis=dict(range=[0, 1], showticklabels=False, ticks='', gridcolor=IZGARA, showline=False),
        angularaxis=dict(gridcolor=IZGARA, linecolor=IZGARA),
    ))


def duygu_haritasi(df, key='duygu_haritasi'):
    ornek = df.sample(min(600, len(df)), random_state=42)
    fig = go.Figure()
    for duygu, renk in DUYGU_RENK.items():
        d = ornek[ornek['duygu'] == duygu]
        fig.add_trace(go.Scatter(
            x=d['valence'], y=d['energy'], mode='markers', name=duygu,
            marker=dict(size=9, color=renk, opacity=0.75, line=dict(width=1, color='white')),
            customdata=d[['sanatci', 'sarki_adi', 'hava_durumu']],
            hovertemplate='<b>%{customdata[1]}</b><br>%{customdata[0]}<br>%{customdata[2]}<extra></extra>',
        ))
    fig.add_vline(x=0.5, line=dict(color=IZGARA, width=2))
    fig.add_hline(y=0.5, line=dict(color=IZGARA, width=2))
    for x, y, yazi in [(0.02, 0.98, 'Gergin / güçlü'), (0.98, 0.98, 'Neşeli'),
                       (0.02, 0.02, 'Hüzünlü'), (0.98, 0.02, 'Huzurlu')]:
        fig.add_annotation(x=x, y=y, text=yazi, showarrow=False, opacity=0.55,
                           xanchor='left' if x < 0.5 else 'right')
    fig.update_xaxes(title='Mutluluk', range=[0, 1], showgrid=False, zeroline=False)
    fig.update_yaxes(title='Enerji', range=[0, 1], showgrid=False, zeroline=False)
    _ciz(fig, 520, key, legend=dict(orientation='h', y=1.02, yanchor='bottom', title=None))


def dagilim_grafigi(seri, renkler, ikonlar, key):
    s = seri.value_counts()
    _cubuk([f"{ikonlar.get(k, '')} {k}" for k in s.index], s.values.tolist(),
           [renkler.get(k, '#8B5CF6') for k in s.index], [str(v) for v in s.values], key)


KALPLER = (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120'%3E"
    "%3Ctext x='12' y='34' font-size='18' fill='%23ff8fb1' fill-opacity='.28'%3E%E2%99%A5%3C/text%3E"
    "%3Ctext x='72' y='94' font-size='14' fill='%23d6336c' fill-opacity='.16'%3E%E2%9C%BF%3C/text%3E"
    "%3C/svg%3E\")"
)

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Pacifico&family=Quicksand:wght@500;700&display=swap');

.stApp { background: KALPLER, linear-gradient(160deg, #ffe3ee 0%, #ffd1e3 55%, #f6dcff 100%); }
[data-testid="stHeader"] { background: transparent; }
.stApp, .stApp p, .stApp label, .stApp li, .stApp input, .stApp textarea, .stApp button {
    font-family: 'Quicksand', sans-serif; color: #6B2148;
}
.stApp h1, .stApp h2, .stApp h3, .stApp h4 {
    font-family: 'Pacifico', cursive; font-weight: 400; color: #C2255C;
}
.stApp h1 { text-align: center; text-shadow: 3px 3px 0 #fff; }
.stApp h1::after { content: " 🎀"; }
[data-testid="stTabs"] [role="tablist"] { gap: 8px; flex-wrap: wrap; }
[data-testid="stTabs"] [role="tab"] {
    background: #fff; border: 2px solid #ffb3cc; border-radius: 999px; padding: 4px 16px; height: auto;
}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] { background: #ff8fb1; border-color: #ff8fb1; }
[data-testid="stTabs"] [role="tab"][aria-selected="true"] p { color: #fff; }
[data-baseweb="tab-highlight"], [data-baseweb="tab-border"] { display: none; }
.stApp .stButton button {
    background: #fff; border: 2px solid #ff8fb1; border-radius: 999px; font-weight: 700;
    box-shadow: 0 4px 0 #ffb3cc;
}
.stApp .stButton button:hover { background: #ffe3ee; border-color: #d6336c; }
[data-testid="stAlertContainer"] { background: rgba(255,255,255,.8); border: 2px dashed #ff8fb1; border-radius: 18px; }
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {
    border-radius: 18px; border-color: #ffb3cc; background: #fff;
}
[data-baseweb="base-input"], .stApp input, .stApp textarea { background: #fff; }
audio { border-radius: 999px; border: 2px solid #ffb3cc; }
</style>
""".replace('KALPLER', KALPLER)


def tema():
    st.markdown(CSS, unsafe_allow_html=True)
