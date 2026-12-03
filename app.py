import os
import pandas as pd
import streamlit as st
from io import BytesIO
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

# Configurazione pagina ottimizzata per smartphone
st.set_page_config(
    page_title="Menu & Allergeni Vocale",
    page_icon="👨‍🍳",
    layout="centered"
)

st.title("👨‍🍳 Trascrizione Vocale Menu & Allergeni")
st.caption("Registra il menu a voce: l'AI trascrive i piatti, ordina gli ingredienti e individua gli allergeni.")

# Recupero chiave API da Streamlit Secrets o inserimento manuale
api_key = st.secrets.get("GEMINI_API_KEY", "") if "GEMINI_API_KEY" in st.secrets else ""
if not api_key:
    api_key = st.text_input("🔑 Inserisci la Gemini API Key", type="password")

# Schema strutturato per l'output dell'AI
class PiattoMenu(BaseModel):
    categoria: str = Field(
        description="Categoria del piatto (es. PRIMI, PRIMI PIATTI PREMIUM, SECONDI, SECONDI VEGETARIANI, SECONDI PIATTI VEGANI, CONTORNI, PIZZA MENU, GRILL, FRUTTA)"
    )
    nome_piatto: str = Field(
        description="Nome del piatto scritto interamente in MAIUSCOLO e corretto ortograficamente"
    )
    ingredienti: str = Field(
        description="Elenco degli ingredienti separati da virgola, ciascuno con iniziale maiuscola (es. Sedano, Carote, Cipolle, Patate)"
    )
    allergeni: str = Field(
        description="Allergeni UE 1169/2011 in MAIUSCOLO separati da virgola (GLUTINE, CROSTACEI, UOVA, PESCE, ARACHIDI, SOIA, LATTE, FRUTTA A GUSCIO, SEDANO, SENAPE, SESAMO, SOLFITI, LUPINI, MOLLUSCHI). Se presenti, aggiungere in coda 'con tracce di: ...'. Se assenti scrivere NESSUNO."
    )
    note_ai: str = Field(
        description="Eventuali avvisi per il direttore (es. allergeni dedotti dall'AI non esplicitati a voce come SOLFITI nel vino bianco o GLUTINE nella farina/pasta)"
    )

class MenuGiornaliero(BaseModel):
    data_menu: str = Field(description="Data del menu in formato GG/MM/AAAA se dettata, altrimenti vuoto")
    piatti: list[PiattoMenu]

# Istruzioni per Gemini
PROMPT_SISTEMA = """
Sei un assistente esperto di ristorazione collettiva e sicurezza alimentare HACCP (Reg. UE 1169/2011).
Ascolta l'audio dello chef che detta il menu del giorno ed estrai tutti i piatti in modo strutturato.

Regole fondamentali:
1. NOMI PIATTI: Scrivi il nome del piatto interamente in MAIUSCOLO, correggendo eventuali errori di pronuncia o refusi.
2. INGREDIENTI: Elenca tutti gli ingredienti citati separati da virgola, con la prima lettera di ogni ingrediente in maiuscolo (es. "Sedano, Carote, Cipolle, Vino Bianco, Maizena"). Elimina eventuali duplicati.
3. CALCOLO ALLERGENI: Individua sia gli allergeni dettati esplicitamente dallo chef sia quelli intrinseci agli ingredienti citati (es. Pasta/Farina -> GLUTINE; Vino bianco/aceto -> SOLFITI; Grana/Mozzarella/Burro -> LATTE; Pane grattugiato -> GLUTINE; Maionese -> UOVA, SENAPE; Soia/Edamame -> SOIA).
4. TRACCE: Se lo chef menziona possibili contaminazioni crociate (es. tracce di crostacei, molluschi o frutta a guscio), riportale nel campo allergeni nel formato: "PESCE con tracce di: CROSTACEI, MOLLUSCHI".
5. NOTE AI: Segnala brevemente quali allergeni hai dedotto in automatico dagli ingredienti così il responsabile può verificarli a colpo d'occhio.
"""

def genera_excel(df: pd.DataFrame, data_menu: str) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Menu_Allergeni")
        ws = writer.sheets["Menu_Allergeni"]
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 55)
    return output.getvalue()

# --- INTERFACCIA AUDIO ---
st.subheader("1️⃣ Registra o carica la voce dello Chef")

tab_rec, tab_upload = st.tabs(["🎙️ Registra dal microfono", "📁 Carica file audio"])

audio_bytes = None
mime_type = "audio/wav"

with tab_rec:
    audio_registrato = st.audio_input("Tocca il microfono per iniziare a dettare il menu")
    if audio_registrato is not None:
        audio_bytes = audio_registrato.getvalue()
        mime_type = audio_registrato.type or "audio/wav"

with tab_upload:
    file_caricato = st.file_uploader(
        "Carica un vocale (WhatsApp, Telegram, registratore)",
        type=["ogg", "mp3", "m4a", "wav", "aac"]
    )
    if file_caricato is not None:
        audio_bytes = file_caricato.getvalue()
        mime_type = file_caricato.type or "audio/ogg"

# Pulsante di elaborazione
if audio_bytes and api_key:
    if st.button("🚀 Trascrivi Menu e Calcola Allergeni", type="primary", use_container_width=True):
        with st.spinner("Ascolto lo chef e analizzo ingredienti e allergeni..."):
            try:
                client = genai.Client(api_key=api_key)
                response = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=[
                        PROMPT_SISTEMA,
                        types.Part.from_bytes(data=audio_bytes, mime_type=mime_type)
                    ],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=MenuGiornaliero,
                        temperature=0.1,
                    ),
                )
                dati = MenuGiornaliero.model_validate_json(response.text)
                st.session_state["menu_estratto"] = dati
            except Exception as e:
                st.error(f"Errore durante l'elaborazione audio: {e}")

# --- VISUALIZZAZIONE E MODIFICA RISULTATI ---
if "menu_estratto" in st.session_state:
    dati: MenuGiornaliero = st.session_state["menu_estratto"]
    st.divider()
    st.subheader("2️⃣ Controlla e modifica il Menu")

    data_selezionata = st.text_input("Data Menu", value=dati.data_menu or "")

    righe = [
        {
            "Categoria": p.categoria,
            "Piatto": p.nome_piatto,
            "Ingredienti": p.ingredienti,
            "Allergeni": p.allergeni,
            "Note AI": p.note_ai,
        }
        for p in dati.piatti
    ]
    df_menu = pd.DataFrame(righe)

    # Tabella interattiva modificabile direttamente dal telefono o PC
    df_modificato = st.data_editor(
        df_menu,
        num_rows="dynamic",
        use_container_width=True,
        hide_index=True,
    )

    # Anteprima testuale pronta da copiare/incollare per mail o PDF
    with st.expander("📋 Anteprima testo formattato (pronto da copiare)"):
        testo_formattato = []
        if data_selezionata:
            testo_formattato.append(f"Menu del {data_selezionata}\n")
        for cat, gruppo in df_modificato.groupby("Categoria", sort=False):
            testo_formattato.append(f"=== {cat} ===")
            for _, row in gruppo.iterrows():
                testo_formattato.append(f"{row['Piatto']}")
                testo_formattato.append(f"{row['Ingredienti']}")
                testo_formattato.append(f"ALLERGENI: {row['Allergeni']}\n")
        st.text_area("Testo", value="\n".join(testo_formattato), height=300)

    # Download Excel
    excel_bytes = genera_excel(df_modificato, data_selezionata)
    nome_file = f"Menu_Allergeni_{data_selezionata.replace('/', '-') or 'oggi'}.xlsx"
    st.download_button(
        label="📥 Scarica Tabella Excel (.xlsx)",
        data=excel_bytes,
        file_name=nome_file,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )
