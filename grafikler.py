"""MelodiHava grafikleri: hava ve duyguya göre ortak renk paleti."""
import plotly.graph_objects as go
import streamlit as st

HAVA_RENK = {
    'Güneşli & Sıcak': '#F59E0B',
    'Rüzgarlı & Fırtınalı': '#7C3AED',
    'Yağmurlu & Puslu': '#0E8FB5',
    'Gece Yarısı & Yıldızlı': '#27357E',
}
DUYGU_RENK = {
    'Neşeli & Coşkulu': '#F59E0B',
    'Güçlü & Gaz Verici': '#E5484D',
    'Sakin & Huzurlu': '#12A594',
    'Hüzünlü & Melankolik': '#4C6FBF',
}
YAZI = '#2E2A47'
IZGARA = 'rgba(46,42,71,0.10)'
SEFFAF = 'rgba(0,0,0,0)'


def _rgba(hex_renk, a):
    r, g, b = (int(hex_renk[i:i + 2], 16) for i in (1, 3, 5))
    return f'rgba({r},{g},{b},{a})'


def _ciz(fig, yukseklik, key, **ayar):
    ayar.setdefault('margin', dict(l=10, r=10, t=10, b=10))
    fig.update_layout(height=yukseklik, paper_bgcolor=SEFFAF, plot_bgcolor=SEFFAF,
                      font=dict(color=YAZI, size=13), **ayar)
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
