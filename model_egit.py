import json
import pickle
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split

FEATURES = ['valence', 'energy', 'acousticness', 'danceability', 'instrumentalness', 'tempo']

def egit_ve_kaydet(csv_yolu='sarki_veri_seti.csv'):
    df = pd.read_csv(csv_yolu)
    X = df[FEATURES]

    sonuclar = {}
    for hedef, dosya_adi in [('hava_durumu', 'hava_modeli_v2.pkl'), ('duygu', 'duygu_modeli_v2.pkl')]:
        y = df[hedef]
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )
        model = RandomForestClassifier(
            n_estimators=150,
            class_weight='balanced',
            random_state=42
        )
        model.fit(X_train, y_train)
        y_pred = model.predict(X_test)

        acc = round(accuracy_score(y_test, y_pred) * 100, 2)
        f1 = round(f1_score(y_test, y_pred, average='weighted') * 100, 2)
        sonuclar[hedef] = {'accuracy': acc, 'f1_score': f1}

        model.fit(X, y)
        with open(dosya_adi, 'wb') as mf:
            pickle.dump(model, mf)
        print(f"[{hedef}] Dogruluk (Accuracy): %{acc} | F1-Score: %{f1} -> {dosya_adi} kaydedildi.")

    with open('model_metrikleri_v2.json', 'w', encoding='utf-8') as f:
        json.dump(sonuclar, f, ensure_ascii=False, indent=2)

    return sonuclar

if __name__ == '__main__':
    egit_ve_kaydet()
