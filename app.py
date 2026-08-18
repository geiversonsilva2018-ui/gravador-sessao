import html
import os
import tempfile
import urllib.parse
import uuid
from datetime import datetime
from pathlib import Path

import streamlit as st
from faster_whisper import WhisperModel
from openai import OpenAI
from pydub import AudioSegment
from streamlit_mic_recorder import mic_recorder
from weasyprint import HTML

st.set_page_config(
    page_title="Gravador de Sessão Acessível",
    page_icon=":material/mic:",
    layout="centered",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    html, body, [class*="css"] {
        font-family: "Segoe UI", Arial, sans-serif;
        font-size: 18px;
    }
    h1 { font-size: 32px; }
    h2 { font-size: 26px; }
    h3 { font-size: 22px; }
    .stButton > button, .stDownloadButton > button {
        font-size: 18px;
        min-height: 52px;
        font-weight: 600;
    }
    .stTextArea textarea { font-size: 16px; }
    div[data-testid="stSelectbox"] label, div[data-testid="stFileUploader"] label { font-size: 17px; }
    </style>
    """,
    unsafe_allow_html=True,
)

LIMITE_2_HORAS_MS = 2 * 60 * 60 * 1000
EXTENSOES_PERMITIDAS = {"mp3", "wav", "m4a", "aac"}
PROMPT_WHISPER = "Sessão de psicoterapia entre terapeuta e paciente."
PROMPT_SISTEMA = """
Você é um assistente especializado em processar consultas de psicoterapia.
Sua tarefa é:
1. Organizar as falas identificando [Terapeuta] e [Paciente], mantendo as marcações de tempo (timestamps).
2. Traduzir termos para o Português do Brasil, se necessário.
3. Corrigir gramática e ortografia sem alterar o tom original.
4. Anonimizar dados sensíveis (substitua nomes de pessoas, locais e empresas por [Nome], [Local], etc., para conformidade com a LGPD).
5. No final do texto, crie uma seção chamada "--- RESUMO CLÍNICO ---" contendo:
   - Principais Temas Abordados
   - Evolução do Paciente
   - Pontos de Atenção para a Próxima Sessão
"""


def carregar_config():
    return {
        "api_key": st.secrets.get("USER_OPENAI_API_KEY")
        or os.getenv("USER_OPENAI_API_KEY")
        or "",
        "base_url": st.secrets.get("USER_OPENAI_BASE_URL")
        or os.getenv("USER_OPENAI_BASE_URL")
        or "https://api.groq.com/openai/v1",
        "modelo_transcricao": st.secrets.get("USER_OPENAI_MODELO_TRANSCRICAO")
        or os.getenv("USER_OPENAI_MODELO_TRANSCRICAO")
        or "whisper-1",
        "modelo_gpt": st.secrets.get("USER_OPENAI_MODELO_GPT")
        or os.getenv("USER_OPENAI_MODELO_GPT")
        or "openai/gpt-oss-120b",
        "motor_transcricao": st.secrets.get("USER_MOTOR_TRANSCRICAO")
        or os.getenv("USER_MOTOR_TRANSCRICAO")
        or "local",
        "modelo_whisper": st.secrets.get("USER_WHISPER_MODELO")
        or os.getenv("USER_WHISPER_MODELO")
        or "base",
    }


def chave_valida(cfg):
    return bool(cfg["api_key"]) and "SUA_CHAVE" not in cfg["api_key"]


def criar_client(cfg):
    kwargs = {"api_key": cfg["api_key"]}
    if cfg["base_url"]:
        kwargs["base_url"] = cfg["base_url"]
    return OpenAI(**kwargs)


def formatar_tempo(segundos):
    s = int(segundos)
    h, resto = divmod(s, 3600)
    m, s = divmod(resto, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def salvar_arquivo_temporario(dados, nome_base, extensao):
    dir_tmp = tempfile.mkdtemp(prefix="sessao_")
    caminho = os.path.join(dir_tmp, f"{uuid.uuid4().hex[:8]}_{nome_base}{extensao}")
    with open(caminho, "wb") as f:
        f.write(dados)
    return caminho


def fatiar_audio(caminho_audio, tamanho_minutos):
    audio = AudioSegment.from_file(caminho_audio)
    if len(audio) <= 0:
        raise ValueError("O arquivo de áudio está vazio ou não pôde ser decodificado.")
    if len(audio) > LIMITE_2_HORAS_MS:
        st.warning("O áudio excede 2 horas. Ele será cortado nas primeiras 2 horas.")
        audio = audio[:LIMITE_2_HORAS_MS]

    dir_tmp = tempfile.mkdtemp(prefix="chunks_")
    tamanho_ms = tamanho_minutos * 60 * 1000
    partes = []
    for i, inicio in enumerate(range(0, len(audio), tamanho_ms)):
        chunk = audio[inicio:inicio + tamanho_ms]
        nome_chunk = os.path.join(dir_tmp, f"chunk_{i}.mp3")
        chunk.export(nome_chunk, format="mp3")
        partes.append(nome_chunk)
    return partes, dir_tmp


@st.cache_resource(show_spinner=False)
def carregar_modelo_whisper(tamanho_modelo):
    return WhisperModel(tamanho_modelo, device="cpu", compute_type="int8")


def transcrever_audio_local(caminho_arquivo, cfg):
    modelo = carregar_modelo_whisper(cfg["modelo_whisper"])
    segmentos, _info = modelo.transcribe(
        caminho_arquivo,
        language="pt",
        beam_size=5,
        vad_filter=True,
    )
    return [{"start": seg.start, "text": seg.text} for seg in segmentos]


def transcrever_audio_api(client, caminho_arquivo, cfg):
    with open(caminho_arquivo, "rb") as f:
        resposta = client.audio.transcriptions.create(
            model=cfg["modelo_transcricao"],
            file=f,
            language="pt",
            response_format="verbose_json",
            prompt=PROMPT_WHISPER,
        )
    segmentos = getattr(resposta, "segments", None)
    if segmentos:
        return [{"start": seg.start, "text": seg.text} for seg in segmentos]
    return [{"start": 0, "text": resposta.text or ""}]


def transcrever_audio(client, cfg, caminho_arquivo):
    if cfg["motor_transcricao"] == "local":
        return transcrever_audio_local(caminho_arquivo, cfg)
    return transcrever_audio_api(client, caminho_arquivo, cfg)


def construir_texto_com_tempo(segmentos):
    linhas = []
    for seg in segmentos or []:
        texto = (seg.get("text") or "").strip()
        if texto:
            linhas.append(f"[{formatar_tempo(seg.get('start') or 0)}] {texto}")
    return "\n".join(linhas)


def processar_com_gpt(client, texto_bruto, modelo):
    resposta = client.chat.completions.create(
        model=modelo,
        temperature=0.2,
        messages=[
            {"role": "system", "content": PROMPT_SISTEMA},
            {"role": "user", "content": f"Transcrição com tempo:\n{texto_bruto}"},
        ],
    )
    return resposta.choices[0].message.content


def processar_audio(client, cfg, caminho_arquivo, tamanho_minutos):
    partes, dir_tmp = fatiar_audio(caminho_arquivo, tamanho_minutos)
    try:
        textos = []
        barra = st.progress(0.0, text="Preparando transcrição...")
        total = len(partes)
        for idx, parte in enumerate(partes, 1):
            segmentos = transcrever_audio(client, cfg, parte)
            textos.append(construir_texto_com_tempo(segmentos))
            barra.progress(idx / total, text=f"Transcrevendo parte {idx} de {total}...")
        texto_transcricao = "\n".join(textos)
        if client is not None:
            barra.progress(1.0, text="Otimizando e anonimizando o texto...")
            resultado = processar_com_gpt(client, texto_transcricao, cfg["modelo_gpt"])
            return resultado, True
        return texto_transcricao, False
    finally:
        for parte in partes:
            try:
                os.remove(parte)
            except OSError:
                pass
        try:
            os.rmdir(dir_tmp)
        except OSError:
            pass


@st.cache_data(show_spinner=False)
def gerar_pdf_bytes(texto_conteudo):
    conteudo_seguro = html.escape(texto_conteudo or "")
    data_geracao = datetime.now().strftime("%d/%m/%Y %H:%M")
    html_template = f"""
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
        <meta charset="utf-8">
        <style>
            @page {{ size: A4; margin: 20mm; background-color: #faf8f5; }}
            body {{ font-family: Helvetica, Arial, sans-serif; font-size: 11pt; color: #1e293b; line-height: 1.5; }}
            h1 {{ color: #0f172a; border-bottom: 2px solid #2563eb; padding-bottom: 6px; font-size: 18pt; }}
            pre {{ font-family: inherit; white-space: pre-wrap; font-size: 11pt; background: #ffffff; padding: 15px; border-radius: 5px; border: 1px solid #cbd5e1; }}
            footer {{ margin-top: 12px; font-size: 9pt; color: #64748b; }}
        </style>
    </head>
    <body>
        <h1>Relatório da Sessão Terapêutica</h1>
        <pre>{conteudo_seguro}</pre>
        <footer>Documento gerado em {data_geracao}. Conteúdo sensível e confidencial.</footer>
    </body>
    </html>
    """
    return HTML(string=html_template).write_pdf()


cfg = carregar_config()
tem_chave = chave_valida(cfg)

with st.sidebar:
    st.header("Configuração")
    if cfg["motor_transcricao"] == "local":
        st.success(f"Transcrição local (grátis) — modelo `{cfg['modelo_whisper']}`")
    else:
        st.info(f"Transcrição via API — `{cfg['modelo_transcricao']}`")
    if tem_chave:
        st.success(f"Resumo clínico: configurado (`{cfg['modelo_gpt']}`)")
    else:
        st.warning(
            "Resumo clínico não configurado. Para ativar de graça, crie uma "
            "conta em console.groq.com e informe a chave gratuita em "
            "`.streamlit/secrets.toml`."
        )
    if cfg["base_url"]:
        st.caption(f"Provedor: `{cfg['base_url']}`")
    tamanho_minutos = st.selectbox(
        "Duração de cada trecho (minutos)",
        options=[5, 8, 10, 15, 20],
        index=1,
        help="Áudios são divididos em trechos para otimizar o tempo de transcrição.",
    )
    st.divider()
    st.caption("Os arquivos de áudio são processados apenas durante a sessão e removidos em seguida.")

st.title("Gravador de Sessão")
st.write("Interface acessível para gravação, transcrição e exportação de sessões terapêuticas.")

if cfg["motor_transcricao"] == "local":
    st.info(
        "A transcrição roda 100% no servidor (Whisper local, gratuito e sem "
        "chave). Se o resumo clínico estiver configurado, o texto é enviado "
        "ao provedor de IA para organização, correção e anonimização. Obtenha "
        "o consentimento do paciente antes de processar dados, conforme a LGPD."
    )
else:
    st.info(
        "O áudio será enviado ao provedor de IA configurado para transcrição "
        "e resumo. Obtenha o consentimento do paciente antes de processar "
        "dados de sessões, conforme a LGPD."
    )

consentimento = st.checkbox(
    "Estou ciente de que os dados podem ser enviados ao provedor de IA "
    "configurado para o resumo clínico e tenho autorização para isso.",
)

st.subheader("Opção 1: Gravar Áudio Agora")
st.caption(
    "Clique em 'Iniciar gravação' e permita o acesso ao microfone quando o "
    "navegador solicitar. Clique em 'Parar gravação' para finalizar."
)
gravacao = mic_recorder(
    start_prompt="Iniciar gravação",
    stop_prompt="Parar gravação",
    just_once=False,
    use_container_width=True,
    format="wav",
    key="gravador_audio",
)

st.subheader("Opção 2: Selecionar Arquivo do Celular")
audio_recebido = st.file_uploader(
    label="Passo 1: Selecionar arquivo de áudio (máximo 2 horas)",
    type=sorted(EXTENSOES_PERMITIDAS),
)

arquivo_para_processar = None

gravacao_audio = gravacao.get("bytes") if gravacao else None
if gravacao_audio:
    arquivo_para_processar = salvar_arquivo_temporario(gravacao_audio, "gravacao", ".wav")

elif audio_recebido:
    extensao = Path(audio_recebido.name).suffix.lower().lstrip(".")
    if extensao in EXTENSOES_PERMITIDAS:
        arquivo_para_processar = salvar_arquivo_temporario(
            audio_recebido.getbuffer(), Path(audio_recebido.name).stem, f".{extensao}"
        )
    else:
        st.warning(f"Formato de arquivo não suportado: `{extensao or 'desconhecido'}`.")

if arquivo_para_processar:
    motor_ok = True
    if cfg["motor_transcricao"] == "api" and not tem_chave:
        motor_ok = False
        st.warning(
            "O motor de transcrição por API exige uma chave configurada em "
            "`.streamlit/secrets.toml`."
        )

    if motor_ok and st.button(
        label="Passo 2: Processar e Gerar Transcrição",
        use_container_width=True,
        type="primary",
        disabled=not consentimento,
    ):
        try:
            client = None
            if tem_chave or cfg["motor_transcricao"] == "api":
                client = criar_client(cfg)
            resultado_final, usou_llm = processar_audio(
                client, cfg, arquivo_para_processar, tamanho_minutos
            )
            st.session_state["resultado_ok"] = True
            st.session_state["resultado"] = resultado_final
            st.session_state["texto_editavel"] = resultado_final
            st.session_state["usou_llm"] = usou_llm
        except Exception as exc:
            msg = str(exc)
            if "insufficient_quota" in msg or "no credits remaining" in msg.lower():
                st.error(
                    "A conta do provedor de IA usada está sem créditos. "
                    "Use o plano gratuito do Groq ou adicione créditos, e "
                    "tente novamente."
                )
            else:
                st.error(f"Não foi possível concluir o processamento: {exc}")
        finally:
            try:
                os.remove(arquivo_para_processar)
                os.rmdir(os.path.dirname(arquivo_para_processar))
            except OSError:
                pass

    if not consentimento:
        st.caption("Marque a caixa de consentimento acima para habilitar o processamento.")

if st.session_state.get("resultado_ok"):
    st.success("Processamento concluído com sucesso!")

    if not st.session_state.get("usou_llm", True):
        st.info(
            "Resumo clínico não gerado porque nenhum provedor de IA está "
            "configurado. Para ativá-lo de graça, crie uma conta em "
            "console.groq.com e informe a chave gratuita em "
            "`.streamlit/secrets.toml` (`USER_OPENAI_API_KEY`)."
        )

    st.header("Resultado da Sessão")
    if "texto_editavel" not in st.session_state:
        st.session_state["texto_editavel"] = st.session_state.get("resultado", "")
    texto_atual = st.text_area(
        label="Texto final da transcrição (editável — toque para selecionar e copiar)",
        key="texto_editavel",
        height=350,
    )

    try:
        pdf_bytes = gerar_pdf_bytes(texto_atual)
        st.download_button(
            label="Baixar Relatório em PDF",
            data=pdf_bytes,
            file_name="transcricao_sessao.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
    except Exception as exc:
        st.error(f"Não foi possível gerar o PDF: {exc}")

    st.download_button(
        label="Baixar Arquivo de Texto (.txt)",
        data=texto_atual or "",
        file_name="transcricao_sessao.txt",
        mime="text/plain",
        use_container_width=True,
    )

    texto_encoded = urllib.parse.quote((texto_atual or "")[:1500])
    url_whatsapp = f"https://wa.me/?text={texto_encoded}"
    st.markdown(
        f'<a href="{url_whatsapp}" target="_blank" style="text-decoration:none;">'
        f'<button style="width:100%; height:52px; background-color:#25D366; color:white; '
        f'border:none; border-radius:5px; font-size:18px; font-weight:600; cursor:pointer;">'
        f'Enviar para o WhatsApp'
        f'</button></a>',
        unsafe_allow_html=True,
    )

    if st.button("Começar nova sessão", use_container_width=True):
        st.session_state["resultado_ok"] = False
        st.session_state.pop("resultado", None)
        st.session_state.pop("texto_editavel", None)
        st.session_state.pop("usou_llm", None)
        st.rerun()
