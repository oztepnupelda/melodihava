import base64
import io
import json
import os
import tempfile
import time

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

from model_egit import FEATURES

st.set_page_config(page_title='MelodiHava AI', page_icon='🎵', layout='wide')

st.markdown("""
<style>
.stApp {
    background: linear-gradient(135deg, #fdf8f5 0%, #f5f0ff 50%, #eef7ff 100%);
}
.kart {
    background: rgba(255, 255, 255, 0.88);
    border-radius: 20px;
    padding: 20px;
    border: 1px solid #ede9fe;
    box-shadow: 0 8px 24px rgba(109, 40, 217, 0.07);
}
</style>
""", unsafe_allow_html=True)

HAVA_IKON = {
    'Güneşli & Sıcak': '☀️',
    'Rüzgarlı & Fırtınalı': '⛈️',
    'Yağmurlu & Puslu': '🌧️',
    'Gece Yarısı & Yıldızlı': '🌙',
}

DUYGU_IKON = {
    'Neşeli & Coşkulu': '😄',
    'Güçlü & Gaz Verici': '🔥',
    'Sakin & Huzurlu': '😌',
    'Hüzünlü & Melankolik': '🥺',
}

EKLENEN_DOSYA = 'eklenen_sarkilar.csv'
# Senin eklediğin şarkılar eğitimde bu kadar "kat" ağırlıkla sayılır
EKLENEN_AGIRLIK = 5
KALIBRASYON_DOSYA = 'kalibrasyon.json'
RECCOBEATS_URL = 'https://api.reccobeats.com/v1/analysis/audio-features'


# ---------------------------------------------------------------------------
# Deezer: şarkı arama + 30 sn önizleme (dinleme)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=1800, show_spinner=False)
def deezer_ara(sorgu, adet=5):
    try:
        r = requests.get('https://api.deezer.com/search',
                         params={'q': sorgu, 'limit': adet}, timeout=15).json()
    except Exception:
        return []
    sonuc = []
    for s in r.get('data', []):
        if s.get('preview'):
            sonuc.append({
                'id': s['id'],
                'sanatci': s['artist']['name'],
                'sarki': s['title'],
                'preview': s['preview'],
            })
    return sonuc


@st.cache_data(ttl=1800, show_spinner=False)
def onizleme_indir(url):
    try:
        return requests.get(url, timeout=30).content
    except Exception:
        return None


def onizleme_cal(sanatci, sarki):
    """Veri setindeki bir şarkının önizlemesini Deezer'dan bulup oynatır."""
    sonuc = deezer_ara(f'artist:"{sanatci}" track:"{sarki}"', 1)
    if not sonuc:
        sonuc = deezer_ara(f'{sanatci} {sarki}', 1)
    if not sonuc:
        st.caption('🔇 Bu şarkı için dinleme önizlemesi bulunamadı.')
        return
    ses = onizleme_indir(sonuc[0]['preview'])
    if ses:
        st.audio(ses, format='audio/mp3')
        st.caption(f"▶️ 30 sn önizleme (Deezer): {sonuc[0]['sanatci']} - {sonuc[0]['sarki']}")
    else:
        st.caption('🔇 Önizleme indirilemedi.')


# ---------------------------------------------------------------------------
# Kullanıcının eklediği şarkılar: ayrı bir GitHub reposunda CSV
# (Streamlit Cloud'da yerel dosyalar kalıcı olmadığı için)
# ---------------------------------------------------------------------------
def github_hazir():
    return 'GITHUB_TOKEN' in st.secrets and 'DATA_REPO' in st.secrets


def _gh(dosya=EKLENEN_DOSYA):
    api = f"https://api.github.com/repos/{st.secrets['DATA_REPO']}/contents/{dosya}"
    headers = {
        'Authorization': f"Bearer {st.secrets['GITHUB_TOKEN']}",
        'Accept': 'application/vnd.github+json',
        'Cache-Control': 'no-cache',
    }
    return api, headers


def eklenenleri_oku():
    """(DataFrame, sha) döner. Dosya yoksa boş DataFrame."""
    if not github_hazir():
        return pd.DataFrame(), None
    api, headers = _gh()
    r = requests.get(api, headers=headers, timeout=15)
    if r.status_code == 404:
        return pd.DataFrame(), None
    r.raise_for_status()
    j = r.json()
    csv = base64.b64decode(j['content']).decode('utf-8')
    return pd.read_csv(io.StringIO(csv)), j['sha']


def veri_setine_ekle(satir):
    """Satırı ekler. Zaten varsa False, eklendiyse True döner."""
    ek, sha = eklenenleri_oku()
    if len(ek) and 'deezer_id' in ek.columns and (ek['deezer_id'] == satir['deezer_id']).any():
        return False
    yeni = pd.concat([ek, pd.DataFrame([satir])], ignore_index=True)
    api, headers = _gh()
    body = {
        'message': f"şarkı eklendi: {satir['sanatci']} - {satir['sarki_adi']}",
        'content': base64.b64encode(yeni.to_csv(index=False).encode('utf-8')).decode(),
    }
    if sha:
        body['sha'] = sha
    requests.put(api, headers=headers, json=body, timeout=15).raise_for_status()
    yukle_veri.clear()
    return True


def veri_setine_toplu_ekle(satirlar):
    """Birden fazla satırı tek yazımda ekler. Eklenen (yeni) satır sayısını döner."""
    ek, sha = eklenenleri_oku()
    mevcut = set(ek['deezer_id'].tolist()) if len(ek) and 'deezer_id' in ek.columns else set()
    yeni_satirlar = [s for s in satirlar if s['deezer_id'] not in mevcut]
    if not yeni_satirlar:
        return 0
    yeni = pd.concat([ek, pd.DataFrame(yeni_satirlar)], ignore_index=True)
    api, headers = _gh()
    body = {
        'message': f"{len(yeni_satirlar)} şarkı eklendi",
        'content': base64.b64encode(yeni.to_csv(index=False).encode('utf-8')).decode(),
    }
    if sha:
        body['sha'] = sha
    requests.put(api, headers=headers, json=body, timeout=30).raise_for_status()
    yukle_veri.clear()
    return len(yeni_satirlar)


# ---------------------------------------------------------------------------
# Model ve veri
# ---------------------------------------------------------------------------
@st.cache_resource(show_spinner="Model eğitiliyor (eklenen şarkılar dahil)...")
def yukle_modeller(_df, satir_sayisi):
    """Temel veri + eklenen şarkılarla Random Forest eğitir.
    satir_sayisi: veri değişince (şarkı eklenince) modelin yeniden eğitilmesi için anahtar."""
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import train_test_split

    veri = _df.dropna(subset=FEATURES + ['hava_durumu', 'duygu']).reset_index(drop=True)
    X = veri[FEATURES]
    if 'tur' in veri.columns:
        agirlik = np.where(veri['tur'] == 'Eklenen', float(EKLENEN_AGIRLIK), 1.0)
    else:
        agirlik = np.ones(len(veri))

    modeller, metrikler = {}, {}
    for hedef in ['hava_durumu', 'duygu']:
        y = veri[hedef]
        idx = np.arange(len(veri))
        try:
            tr, te = train_test_split(idx, test_size=0.2, random_state=42, stratify=y)
        except ValueError:
            tr, te = train_test_split(idx, test_size=0.2, random_state=42)

        # Doğruluk ölçümü için ayrı bir model
        olcum = RandomForestClassifier(n_estimators=300, random_state=42, n_jobs=-1, class_weight='balanced')
        olcum.fit(X.iloc[tr], y.iloc[tr], sample_weight=agirlik[tr])
        metrikler[hedef] = {'accuracy': round(float(olcum.score(X.iloc[te], y.iloc[te])) * 100, 1)}

        # Asıl kullanılan model: tüm veriyle eğitilir
        model = RandomForestClassifier(n_estimators=300, random_state=42, n_jobs=-1, class_weight='balanced')
        model.fit(X, y, sample_weight=agirlik)
        modeller[hedef] = model

    return modeller['hava_durumu'], modeller['duygu'], metrikler


@st.cache_data(ttl=300)
def yukle_veri():
    temel = pd.read_csv('sarki_veri_seti.csv')
    try:
        ek, _ = eklenenleri_oku()
    except Exception:
        ek = pd.DataFrame()
    if len(ek):
        temel = pd.concat([temel, ek], ignore_index=True)
    return temel


def tahmin_goster(ozellik_df, hava_model, duygu_model, baslik):
    hava_pred = hava_model.predict(ozellik_df)[0]
    hava_probs = dict(zip(hava_model.classes_, hava_model.predict_proba(ozellik_df)[0]))
    duygu_pred = duygu_model.predict(ozellik_df)[0]
    duygu_probs = dict(zip(duygu_model.classes_, duygu_model.predict_proba(ozellik_df)[0]))

    st.subheader(f"🎧 {baslik}")
    kaynak = ozellik_df.attrs.get('kaynak')
    if kaynak:
        st.caption(kaynak)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f"""
        <div class="kart">
            <div style="font-size:13px; color:#6b7280; font-weight:600;">HİSSETTİRDİĞİ HAVA DURUMU</div>
            <div style="font-size:26px; font-weight:800; margin:6px 0;">{HAVA_IKON.get(hava_pred, '🌤️')} {hava_pred}</div>
        </div>
        """, unsafe_allow_html=True)
        for k, v in sorted(hava_probs.items(), key=lambda x: -x[1]):
            st.progress(float(v), text=f"{HAVA_IKON.get(k, '')} {k}: %{round(v*100)}")

    with c2:
        st.markdown(f"""
        <div class="kart">
            <div style="font-size:13px; color:#6b7280; font-weight:600;">UYANDIRDIĞI DUYGU</div>
            <div style="font-size:26px; font-weight:800; margin:6px 0;">{DUYGU_IKON.get(duygu_pred, '✨')} {duygu_pred}</div>
        </div>
        """, unsafe_allow_html=True)
        for k, v in sorted(duygu_probs.items(), key=lambda x: -x[1]):
            st.progress(float(v), text=f"{DUYGU_IKON.get(k, '')} {k}: %{round(v*100)}")

    row = ozellik_df.iloc[0]
    tempo_norm = min(1.0, max(0.0, (row['tempo'] - 50) / 140.0))
    fig = go.Figure(data=go.Scatterpolar(
        r=[row['valence'], row['energy'], row['danceability'], row['acousticness'], row['instrumentalness'], tempo_norm],
        theta=['Mutluluk', 'Enerji', 'Ritim/Dans', 'Akustiklik', 'Enstrümantal', 'Tempo'],
        fill='toself',
        line_color='#8b5cf6'
    ))
    fig.update_layout(polar=dict(radialaxis=dict(visible=True, range=[0, 1])), height=320, margin=dict(t=25, b=25))
    st.plotly_chart(fig, use_container_width=True)


def sesten_ozellik_cikar(dosya_yolu):
    import librosa
    y, sr = librosa.load(dosya_yolu, duration=45)
    y = librosa.util.normalize(y)

    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    tempo_val = float(np.atleast_1d(tempo)[0])

    # Normalize edilmis RMS enerjisi ve vurus yogunlugu
    rms = float(np.mean(librosa.feature.rms(y=y)))
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    onset_mean = float(np.mean(onset_env))
    energy = float(np.clip(rms * 2.2 + onset_mean * 0.14, 0.08, 0.96))

    centroid = float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr)))
    acousticness = float(np.clip(1.0 - (centroid / 4200.0), 0.02, 0.96))
    danceability = float(np.clip(onset_mean / 2.6, 0.15, 0.95))

    flatness = float(np.mean(librosa.feature.spectral_flatness(y=y)))
    instrumentalness = float(np.clip(flatness * 6.5, 0.0, 0.95))

    zcr = float(np.mean(librosa.feature.zero_crossing_rate(y=y)))
    chroma = librosa.feature.chroma_stft(y=y, sr=sr)
    # Kaba harmonik parlaklik + tempo ile valence tahmini
    chroma_std = float(np.std(np.mean(chroma, axis=1)))
    valence = float(np.clip(0.32 + (tempo_val - 80) / 220.0 + zcr * 0.9 + chroma_std * 0.6 - acousticness * 0.18, 0.08, 0.95))

    return pd.DataFrame([{
        'valence': round(valence, 3),
        'energy': round(energy, 3),
        'acousticness': round(acousticness, 3),
        'danceability': round(danceability, 3),
        'instrumentalness': round(instrumentalness, 3),
        'tempo': round(tempo_val, 1),
    }])


def ham_ozellik_baytindan(ses_bayt, uzanti):
    """Kalibrasyonsuz (ham) ses analizi."""
    with tempfile.NamedTemporaryFile(delete=False, suffix=uzanti) as tmp:
        tmp.write(ses_bayt)
        yol = tmp.name
    try:
        return sesten_ozellik_cikar(yol)
    finally:
        if os.path.exists(yol):
            os.remove(yol)


# ---------------------------------------------------------------------------
# Kalibrasyon: ses analizinin çıktısını veri setinin dağılımına oturtur
# ---------------------------------------------------------------------------
def kalibrasyon_oku():
    if not github_hazir():
        return None, None
    api, headers = _gh(KALIBRASYON_DOSYA)
    r = requests.get(api, headers=headers, timeout=15)
    if r.status_code == 404:
        return None, None
    r.raise_for_status()
    j = r.json()
    return json.loads(base64.b64decode(j['content']).decode('utf-8')), j['sha']


def kalibrasyon_yaz(kal, sha):
    api, headers = _gh(KALIBRASYON_DOSYA)
    body = {
        'message': 'kalibrasyon güncellendi',
        'content': base64.b64encode(json.dumps(kal, ensure_ascii=False).encode('utf-8')).decode(),
    }
    if sha:
        body['sha'] = sha
    requests.put(api, headers=headers, json=body, timeout=30).raise_for_status()
    yukle_kalibrasyon.clear()


@st.cache_data(ttl=300)
def yukle_kalibrasyon():
    try:
        kal, _ = kalibrasyon_oku()
    except Exception:
        kal = None
    return kal


def kalibre_et(oz_df):
    """Kalibrasyon varsa ses analizi değerlerini veri seti ölçeğine çevirir."""
    kal = yukle_kalibrasyon()
    if not kal:
        return oz_df
    out = oz_df.copy()
    for f in FEATURES:
        k = kal.get(f)
        if not k:
            continue
        if 'sabit' in k:
            out[f] = k['sabit']
        else:
            ses_q = np.array(k['ses'], dtype=float)
            veri_q = np.array(k['veri'], dtype=float)
            p = np.linspace(0, 1, len(ses_q))
            yuzdelik = np.interp(out[f].astype(float), ses_q, p)
            out[f] = np.interp(yuzdelik, np.linspace(0, 1, len(veri_q)), veri_q)
    return out.round(3)


MIME = {'.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.ogg': 'audio/ogg'}


def _kisalt_wav(ses_bayt, uzanti):
    """5 MB'tan büyük dosyaların ilk 30 saniyesini küçük bir WAV'a çevirir."""
    import librosa
    import soundfile as sf
    with tempfile.NamedTemporaryFile(delete=False, suffix=uzanti) as tmp:
        tmp.write(ses_bayt)
        yol = tmp.name
    try:
        y, sr = librosa.load(yol, sr=44100, mono=True, duration=30)
    finally:
        if os.path.exists(yol):
            os.remove(yol)
    buf = io.BytesIO()
    sf.write(buf, y, sr, format='WAV', subtype='PCM_16')
    return buf.getvalue(), '.wav'


@st.cache_data(show_spinner=False, max_entries=100)
def _recco_cagri(ses_bayt, uzanti):
    """ReccoBeats ses analizi (Spotify tarzı özellikler). Hata olursa istisna fırlatır, bu yüzden önbelleğe alınmaz."""
    if len(ses_bayt) > 4_500_000:
        ses_bayt, uzanti = _kisalt_wav(ses_bayt, uzanti)
    time.sleep(0.4)  # hız sınırına takılmamak için
    for deneme in range(2):
        r = requests.post(
            RECCOBEATS_URL,
            files={'audioFile': ('sarki' + uzanti, ses_bayt, MIME.get(uzanti, 'audio/mpeg'))},
            timeout=90,
        )
        if r.status_code == 429 and deneme == 0:
            bekle = r.headers.get('Retry-After', '3')
            time.sleep(min(int(bekle) if str(bekle).isdigit() else 3, 10))
            continue
        r.raise_for_status()
        j = r.json()
        return {f: float(j[f]) for f in FEATURES}
    raise RuntimeError('ReccoBeats yanıt vermedi')


def ses_baytindan_ozellik(ses_bayt, uzanti):
    """Önce ReccoBeats'ten Spotify tarzı özellikleri alır; olmazsa yerel (yaklaşık) analize düşer."""
    uzanti = uzanti.lower() if uzanti else '.mp3'
    try:
        d = _recco_cagri(ses_bayt, uzanti)
        oz = pd.DataFrame([{f: round(d[f], 3) for f in FEATURES}])
        oz.attrs['kaynak'] = 'Özellik kaynağı: ReccoBeats (Spotify tarzı ses analizi)'
        return oz
    except Exception:
        oz = kalibre_et(ham_ozellik_baytindan(ses_bayt, uzanti))
        oz.attrs['kaynak'] = 'Özellik kaynağı: yerel yaklaşık analiz (ReccoBeats\'e ulaşılamadı)'
        return oz


def kalibrasyon_calistir(df, n):
    """Veri setinden n şarkının önizlemesini analiz edip ses analizi ile veri seti değerlerini karşılaştırır."""
    temel = df[df['tur'] != 'Eklenen'] if 'tur' in df.columns else df
    ornek = temel.sample(min(n * 3, len(temel)))
    ses_v, veri_v = [], []
    ilerleme = st.progress(0.0)
    for _, r in ornek.iterrows():
        if len(ses_v) >= n:
            break
        ilerleme.progress(min(len(ses_v) / n, 1.0), text=f"{len(ses_v)}/{n} şarkı analiz edildi")
        sonuc = deezer_ara(f'artist:"{r["sanatci"]}" track:"{r["sarki_adi"]}"', 1)
        if not sonuc:
            continue
        ses = onizleme_indir(sonuc[0]['preview'])
        if ses is None:
            continue
        try:
            oz = ham_ozellik_baytindan(ses, '.mp3')
        except Exception:
            continue
        ses_v.append(oz.iloc[0][FEATURES].astype(float).values)
        veri_v.append(r[FEATURES].astype(float).values)
    ilerleme.empty()

    if len(ses_v) < 20:
        st.error(f"Yalnızca {len(ses_v)} şarkı bulunup analiz edilebildi (en az 20 gerekir). Veri setindeki şarkılar Deezer'da bulunamıyor olabilir.")
        return

    ses_a, veri_a = np.array(ses_v), np.array(veri_v)
    q = np.linspace(0, 1, 101)
    kal = {'n': len(ses_a), 'rapor': {}}
    bilgili = 0
    for j, f in enumerate(FEATURES):
        rho = pd.Series(ses_a[:, j]).corr(pd.Series(veri_a[:, j]), method='spearman')
        rho = 0.0 if np.isnan(rho) else float(rho)
        kal['rapor'][f] = round(rho, 2)
        hedef = temel[f].astype(float).dropna()
        if rho >= 0.2:
            bilgili += 1
            kal[f] = {
                'ses': np.quantile(ses_a[:, j], q).round(4).tolist(),
                'veri': np.quantile(hedef, q).round(4).tolist(),
            }
        else:
            kal[f] = {'sabit': round(float(hedef.median()), 4)}

    if bilgili < 2:
        st.error(
            "Ses analizi, veri setindeki değerlerle yeterince ilişkili çıkmadı "
            f"(korelasyonlar: {kal['rapor']}). Bu durumda kalibrasyon işe yaramaz ve kaydedilmedi."
        )
        return

    _, sha = kalibrasyon_oku()
    kalibrasyon_yaz(kal, sha)
    st.session_state['kal_mesaj'] = f"✅ Kalibrasyon kaydedildi ({len(ses_a)} şarkı, {bilgili}/{len(FEATURES)} özellik ayarlandı)."
    st.rerun()


# --- Ana Uygulama ---
df = yukle_veri()
hava_model, duygu_model, metrikler = yukle_modeller(df, len(df))

st.title("🎵 MelodiHava — Şarkının Hava Durumu & Duygu Tahmincisi")
st.caption(f"İçerisinde {len(df)} hazır şarkı yüklüdür (Russell 2D Duygu Modeli + Random Forest).")

tab1, tab_net, tab_toplu, tab2, tab3 = st.tabs([
    "🔍 Şarkı Söyle / Veri Setinden Seç",
    "🌐 Şarkı Bul, Dinle & Veri Setine Ekle",
    "📚 Toplu Şarkı Ekle (Çoklu Eğitim)",
    "🎙️ MP3 / WAV Şarkı Yükle (Ses Analizi)",
    "📊 Veri Seti & Model Başarısı"
])

with tab1:
    arama = st.text_input("Şarkı veya sanatçı adı yaz (örn: UZI, Tarkan, Cem Adrian, Coldplay):", "")
    if arama.strip():
        filtreli = df[
            df['sarki_adi'].str.contains(arama, case=False, na=False) |
            df['sanatci'].str.contains(arama, case=False, na=False)
        ]
    else:
        filtreli = df.head(100)

    if len(filtreli) == 0:
        st.warning("Veri setinde bu isimle eşleşen şarkı bulunamadı. 'Şarkı Bul, Dinle & Veri Setine Ekle' sekmesinden internetten arayabilir ya da MP3/WAV yükleyebilirsin.")
    else:
        secenekler = [f"{r['sanatci']} - {r['sarki_adi']} ({r['tur']})" for _, r in filtreli.head(60).iterrows()]
        secilen_idx = st.selectbox("Eşleşen şarkılardan birini seç:", range(len(secenekler)), format_func=lambda i: secenekler[i])
        secilen_satir = filtreli.iloc[secilen_idx]

        # Seçilen şarkıyı dinle
        onizleme_cal(secilen_satir['sanatci'], secilen_satir['sarki_adi'])

        # Veri setinde kayıtlı (senin ya da veri setinin) etiket
        st.success(
            f"📌 Veri setindeki etiket: "
            f"{HAVA_IKON.get(secilen_satir['hava_durumu'], '')} {secilen_satir['hava_durumu']}  ·  "
            f"{DUYGU_IKON.get(secilen_satir['duygu'], '')} {secilen_satir['duygu']}"
        )
        st.caption("Aşağıdaki sonuç ise modelin kendi tahminidir.")

        tahmin_goster(pd.DataFrame([secilen_satir[FEATURES]]), hava_model, duygu_model, f"{secilen_satir['sanatci']} - {secilen_satir['sarki_adi']}")

with tab_net:
    st.info("Şarkı adını yaz; önizlemesini dinle, ses analizinden hava tahminini gör. İstersen sen doğru etiketi seçip veri setine ekleyebilirsin.")
    if 'ekle_mesaj' in st.session_state:
        st.success(st.session_state.pop('ekle_mesaj'))

    sorgu = st.text_input("Şarkı adı (sanatçı + şarkı, örn: Tarkan Dudu):", key="net_sorgu")

    if sorgu.strip():
        bulunan = deezer_ara(sorgu.strip(), 5)
        if not bulunan:
            st.warning("Şarkı bulunamadı. Sanatçı adını da ekleyerek tekrar dene.")
        else:
            idx = st.radio(
                "Bulunan şarkılar:",
                range(len(bulunan)),
                format_func=lambda i: f"{bulunan[i]['sanatci']} - {bulunan[i]['sarki']}",
            )
            sec = bulunan[idx]
            ses = onizleme_indir(sec['preview'])

            if ses is None:
                st.error("Önizleme indirilemedi, başka bir sonuç seç ya da tekrar dene.")
            else:
                st.audio(ses, format='audio/mp3')

                if 'deezer_id' in df.columns:
                    kayitli = df[df['deezer_id'] == sec['id']]
                    if len(kayitli):
                        k = kayitli.iloc[0]
                        st.success(
                            f"📌 Bu şarkıyı daha önce eklemişsin: "
                            f"{HAVA_IKON.get(k['hava_durumu'], '')} {k['hava_durumu']}  ·  "
                            f"{DUYGU_IKON.get(k['duygu'], '')} {k['duygu']}"
                        )

                if st.button("🔮 Havasını tahmin et", key="net_tahmin"):
                    with st.spinner("Ses özellikleri analiz ediliyor..."):
                        ozellik = ses_baytindan_ozellik(ses, '.mp3')
                    st.session_state['net_sonuc'] = {
                        'id': sec['id'],
                        'sanatci': sec['sanatci'],
                        'sarki': sec['sarki'],
                        'ozellik': ozellik,
                    }

                s = st.session_state.get('net_sonuc')
                if s and s['id'] == sec['id']:
                    st.write("**Sesten Çıkarılan Özellikler:**", s['ozellik'])
                    tahmin_goster(s['ozellik'], hava_model, duygu_model, f"{s['sanatci']} - {s['sarki']}")

                    st.markdown("---")
                    st.subheader("➕ Veri setine ekle")
                    st.caption("Modelin tahmini yanlışsa kendi hissettiğin doğru etiketi seç.")

                    hava_listesi = list(HAVA_IKON.keys())
                    duygu_listesi = list(DUYGU_IKON.keys())
                    hava_tahmin = hava_model.predict(s['ozellik'])[0]
                    duygu_tahmin = duygu_model.predict(s['ozellik'])[0]

                    e1, e2 = st.columns(2)
                    with e1:
                        hava_secim = st.selectbox(
                            "Bu şarkı hangi hava?",
                            hava_listesi,
                            index=hava_listesi.index(hava_tahmin) if hava_tahmin in hava_listesi else 0,
                            format_func=lambda k: f"{HAVA_IKON[k]} {k}",
                            key=f"hava_{s['id']}",
                        )
                    with e2:
                        duygu_secim = st.selectbox(
                            "Hangi duyguyu uyandırıyor?",
                            duygu_listesi,
                            index=duygu_listesi.index(duygu_tahmin) if duygu_tahmin in duygu_listesi else 0,
                            format_func=lambda k: f"{DUYGU_IKON[k]} {k}",
                            key=f"duygu_{s['id']}",
                        )

                    if not github_hazir():
                        st.warning("Kalıcı kayıt için Secrets'ta GITHUB_TOKEN ve DATA_REPO ayarlanmalı.")
                    elif st.button("✅ Veri setine ekle", key=f"ekle_{s['id']}"):
                        satir = {
                            'sanatci': s['sanatci'],
                            'sarki_adi': s['sarki'],
                            'tur': 'Eklenen',
                            **s['ozellik'].iloc[0].to_dict(),
                            'duygu': duygu_secim,
                            'hava_durumu': hava_secim,
                            'deezer_id': s['id'],
                        }
                        try:
                            if veri_setine_ekle(satir):
                                st.session_state['ekle_mesaj'] = (
                                    f"✅ '{satir['sanatci']} - {satir['sarki_adi']}' veri setine eklendi "
                                    f"ve model bu şarkıyla yeniden eğitildi. 🎉"
                                )
                                st.rerun()
                            else:
                                st.warning("Bu şarkı zaten eklenmiş.")
                        except Exception as e:
                            st.error(f"Kaydedilemedi: {e}")

with tab_toplu:
    st.info("Her satıra bir şarkı yaz (sanatçı + şarkı). Hepsi bulunup analiz edilir; etiketleri düzeltip tek seferde ekleyebilirsin. Model tek seferde, bir kez eğitilir.")

    if 'toplu_mesaj' in st.session_state:
        st.success(st.session_state.pop('toplu_mesaj'))

    liste = st.text_area(
        "Şarkı listesi (en fazla 15 satır):",
        height=180,
        placeholder="Tarkan Dudu\nCem Adrian Yan Yana\nColdplay Yellow",
        key="toplu_liste",
    )

    if st.button("🔍 Bul ve analiz et", key="toplu_bul"):
        satirlar_ham = [l.strip() for l in liste.splitlines() if l.strip()][:15]
        if not satirlar_ham:
            st.warning("Önce en az bir şarkı yaz.")
        else:
            kayitlar, ozellikler, bulunamayan, gorulen = [], {}, [], set()
            ilerleme = st.progress(0.0)
            for n, satir in enumerate(satirlar_ham):
                ilerleme.progress(n / len(satirlar_ham), text=f"Analiz ediliyor: {satir}")
                sonuc = deezer_ara(satir, 1)
                if not sonuc or sonuc[0]['id'] in gorulen:
                    bulunamayan.append(satir)
                    continue
                ses = onizleme_indir(sonuc[0]['preview'])
                if ses is None:
                    bulunamayan.append(satir)
                    continue
                try:
                    oz = ses_baytindan_ozellik(ses, '.mp3')
                except Exception:
                    bulunamayan.append(satir)
                    continue
                gorulen.add(sonuc[0]['id'])
                ozellikler[sonuc[0]['id']] = oz.iloc[0].to_dict()
                kayitlar.append({
                    'Ekle': True,
                    'Sanatçı': sonuc[0]['sanatci'],
                    'Şarkı': sonuc[0]['sarki'],
                    'Hava': hava_model.predict(oz)[0],
                    'Duygu': duygu_model.predict(oz)[0],
                    'id': sonuc[0]['id'],
                })
            ilerleme.empty()
            st.session_state['toplu_df'] = pd.DataFrame(kayitlar)
            st.session_state['toplu_oz'] = ozellikler
            st.session_state['toplu_yok'] = bulunamayan

    if st.session_state.get('toplu_yok'):
        st.warning("Bulunamayan veya analiz edilemeyen: " + ", ".join(st.session_state['toplu_yok']))

    tdf = st.session_state.get('toplu_df')
    if tdf is not None and len(tdf):
        st.caption("Hava ve Duygu sütunları modelin tahminidir. Yanlış olanları kendi hissine göre değiştir, eklemek istemediklerin için 'Ekle' kutusunu kaldır.")
        duzenlenen = st.data_editor(
            tdf,
            hide_index=True,
            use_container_width=True,
            key="toplu_editor",
            disabled=['Sanatçı', 'Şarkı', 'id'],
            column_config={
                'id': None,
                'Hava': st.column_config.SelectboxColumn('Hava', options=list(hava_model.classes_), required=True),
                'Duygu': st.column_config.SelectboxColumn('Duygu', options=list(duygu_model.classes_), required=True),
            },
        )
        secili = duzenlenen[duzenlenen['Ekle']]

        if not github_hazir():
            st.warning("Kalıcı kayıt için Secrets'ta GITHUB_TOKEN ve DATA_REPO ayarlanmalı.")
        elif st.button(f"✅ Seçilen {len(secili)} şarkıyı veri setine ekle", key="toplu_ekle", disabled=len(secili) == 0):
            ozellikler = st.session_state['toplu_oz']
            satirlar = [{
                'sanatci': r['Sanatçı'],
                'sarki_adi': r['Şarkı'],
                'tur': 'Eklenen',
                **ozellikler[int(r['id'])],
                'duygu': r['Duygu'],
                'hava_durumu': r['Hava'],
                'deezer_id': int(r['id']),
            } for _, r in secili.iterrows()]
            try:
                eklenen = veri_setine_toplu_ekle(satirlar)
                st.session_state['toplu_mesaj'] = (
                    f"✅ {eklenen} yeni şarkı eklendi ve model yeniden eğitildi."
                    + (f" ({len(satirlar) - eklenen} şarkı zaten ekliydi.)" if eklenen < len(satirlar) else "")
                )
                for k in ('toplu_df', 'toplu_oz', 'toplu_yok'):
                    st.session_state.pop(k, None)
                st.rerun()
            except Exception as e:
                st.error(f"Kaydedilemedi: {e}")

with tab2:
    st.info("Bilgisayarından herhangi bir `.mp3`, `.wav` veya `.ogg` şarkı dosyası yükle; ses dalgasından tempo, enerji ve akustiklik çıkarılıp modelle tahmin edilsin.")
    yuklenen = st.file_uploader("Şarkı dosyası seç", type=["mp3", "wav", "ogg"])
    if yuklenen is not None:
        st.audio(yuklenen)
        with st.spinner("Ses özellikleri analiz ediliyor..."):
            suffix = os.path.splitext(yuklenen.name)[1].lower()
            ses_df = ses_baytindan_ozellik(yuklenen.getvalue(), suffix)
        st.write("**Sesten Çıkarılan Özellikler:**", ses_df)
        tahmin_goster(ses_df, hava_model, duygu_model, yuklenen.name)

with tab3:
    eklenen_sayi = int((df['tur'] == 'Eklenen').sum()) if 'tur' in df.columns else 0
    st.caption(f"Senin eklediğin şarkı sayısı: {eklenen_sayi} (eğitimde her biri {EKLENEN_AGIRLIK} kat ağırlıkla sayılır).")
    m1, m2, m3 = st.columns(3)
    m1.metric("Toplam Şarkı", f"{len(df)}")
    m2.metric("Hava Durumu Modeli Doğruluğu", f"%{metrikler['hava_durumu']['accuracy']}")
    m3.metric("Duygu Modeli Doğruluğu", f"%{metrikler['duygu']['accuracy']}")

    fig_scatter = px.scatter(
        df.sample(min(600, len(df)), random_state=42),
        x="valence", y="energy", color="duygu",
        hover_data=["sanatci", "sarki_adi", "hava_durumu"],
        title="Şarkıların Mutluluk (Valence) ve Enerji (Energy) Dağılımı (Russell Duygu Modeli)"
    )
    st.plotly_chart(fig_scatter, use_container_width=True)

    d1, d2 = st.columns(2)
    with d1:
        st.write("**Hava etiketi dağılımı**")
        st.bar_chart(df['hava_durumu'].value_counts())
    with d2:
        st.write("**Duygu etiketi dağılımı**")
        st.bar_chart(df['duygu'].value_counts())

    with st.expander("🛠️ Ses analizini kalibre et (tahminler hep aynı havaya kayıyorsa)"):
        if 'kal_mesaj' in st.session_state:
            st.success(st.session_state.pop('kal_mesaj'))
        kal = yukle_kalibrasyon()
        if kal:
            st.write(f"Kalibrasyon aktif ({kal['n']} şarkıyla). Korelasyon, ses analizinin veri setindeki değerle ne kadar uyuştuğunu gösterir.")
            st.dataframe(pd.DataFrame([{
                'Özellik': f,
                'Korelasyon': kal['rapor'].get(f),
                'Durum': 'ayarlandı' if 'ses' in kal.get(f, {}) else 'sabitlendi (zayıf bağ)',
            } for f in FEATURES]), hide_index=True)
        else:
            st.write("Henüz kalibrasyon yok. Yüklediğin ve internetten bulduğun şarkıların tahmini ham ses analizine dayanıyor.")
        n_kal = st.slider("Kaç şarkıyla kalibre edilsin?", 30, 100, 50, step=10)
        if not github_hazir():
            st.warning("Kalibrasyonu kaydetmek için Secrets'ta GITHUB_TOKEN ve DATA_REPO ayarlanmalı.")
        elif st.button("Kalibrasyonu çalıştır", key="kal_calistir"):
            kalibrasyon_calistir(df, n_kal)

    st.dataframe(df.head(100), use_container_width=True)
