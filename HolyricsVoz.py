import os
import sys
import queue
import json
import time
import re
import configparser
import requests
import sounddevice as sd
import keyboard
from vosk import Model, KaldiRecognizer
from thefuzz import fuzz

if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG_PATH = os.path.join(BASE_DIR, "config.ini")
MODEL_PATH = os.path.join(BASE_DIR, "model")

def carregar_configuracoes():
    config = configparser.ConfigParser()
    if not os.path.exists(CONFIG_PATH):
        config["HOLYRICS"] = {
            "ip": "127.0.0.1",
            "porta": "8091",
            "token": "COLE_SEU_TOKEN_AQUI"
        }
        config["VOZ"] = {
            "similaridade_minima": "65",
            "cooldown_segundos": "2.0",
            "palavras_finais": "3",
            "microfone": "1"
        }
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            config.write(f)
        print(f"[AVISO] Arquivo 'config.ini' criado em: {CONFIG_PATH}")
        input("Cole seu Token no config.ini, salve e pressione ENTER...")
        sys.exit(0)

    config.read(CONFIG_PATH, encoding="utf-8")
    return config

cfg = carregar_configuracoes()
HOLYRICS_IP = cfg.get("HOLYRICS", "ip", fallback="127.0.0.1").strip()
HOLYRICS_PORT = cfg.get("HOLYRICS", "porta", fallback="8091").strip()
HOLYRICS_TOKEN = cfg.get("HOLYRICS", "token", fallback="").strip()

SIMILARIDADE_MINIMA = cfg.getint("VOZ", "similaridade_minima", fallback=65)
COOLDOWN_SEGUNDOS = cfg.getfloat("VOZ", "cooldown_segundos", fallback=2.0)
PALAVRAS_FINAIS = cfg.getint("VOZ", "palavras_finais", fallback=3)
MIC_CONFIG = cfg.get("VOZ", "microfone", fallback="1").strip()

if not HOLYRICS_TOKEN or HOLYRICS_TOKEN == "COLE_SEU_TOKEN_AQUI":
    print("[ERRO CRÍTICO] Token não configurado no arquivo config.ini!")
    input("Pressione ENTER para sair...")
    sys.exit(1)

if not os.path.exists(MODEL_PATH):
    print(f"[ERRO CRÍTICO] Pasta 'model' não encontrada em: {MODEL_PATH}")
    input("Pressione ENTER para sair...")
    sys.exit(1)

def resolver_microfone(mic_cfg):
    print("\n--- MICROFONES DISPONÍVEIS NO WINDOWS ---")
    dispositivos = sd.query_devices()
    for idx, dev in enumerate(dispositivos):
        if dev['max_input_channels'] > 0:
            print(f"  [{idx}] {dev['name']}")
    print("-----------------------------------------\n")

    if mic_cfg.lower() == "auto" or mic_cfg == "":
        print("[ÁUDIO] Usando microfone padrão do Windows.")
        return None

    if mic_cfg.isdigit():
        idx = int(mic_cfg)
        if 0 <= idx < len(dispositivos) and dispositivos[idx]['max_input_channels'] > 0:
            print(f"[ÁUDIO] Usando microfone ID [{idx}]: {dispositivos[idx]['name']}")
            return idx

    for idx, dev in enumerate(dispositivos):
        if dev['max_input_channels'] > 0 and mic_cfg.lower() in dev['name'].lower():
            print(f"[ÁUDIO] Microfone encontrado [{idx}]: {dev['name']}")
            return idx

    print(f"[AVISO] Microfone '{mic_cfg}' não encontrado. Usando o padrão do Windows.")
    return None

DEVICE_ID = resolver_microfone(MIC_CONFIG)

escuta_ativa = False
recognizer = None

def ativar_escuta():
    global escuta_ativa, recognizer
    if not escuta_ativa:
        escuta_ativa = True
        print("\n>>> [F5 PRESSIONADO] RECONHECIMENTO DE VOZ ATIVO! <<<")
        if recognizer:
            recognizer.Reset()

def pausar_escuta():
    global escuta_ativa
    if escuta_ativa:
        escuta_ativa = False
        print("\n>>> [ESC PRESSIONADO] RECONHECIMENTO PAUSADO. <<<")

keyboard.add_hotkey('f5', ativar_escuta)
keyboard.add_hotkey('esc', pausar_escuta)

SAMPLE_RATE = 16000
audio_queue = queue.Queue(maxsize=50)
ultimo_avanco = 0
ultimo_slide_id = None
ultimo_item_id = None
ultimo_erro_api = 0
ultimo_log_voz = ""
aviso_sem_projecao = False

PALAVRAS_CURTAS_BASE = [
    "a", "e", "é", "o", "ó", "u", "ai", "ao", "as", "os", "à", "às",
    "da", "de", "do", "em", "eu", "já", "lá", "me", "na", "no", "nós",
    "ou", "pé", "pó", "pra", "pro", "que", "se", "sé", "si", "só", "te",
    "ti", "tu", "um", "vai", "vem", "ver", "vi", "vê", "vos"
]

def api_holyrics(acao, payload=None):
    global ultimo_erro_api
    if payload is None:
        payload = {}
    url = f"http://{HOLYRICS_IP}:{HOLYRICS_PORT}/api/{acao}?token={HOLYRICS_TOKEN}"
    try:
        resp = requests.post(url, json=payload, timeout=0.8)
        if resp.status_code == 200:
            return resp.json()
        else:
            if time.time() - ultimo_erro_api > 10:
                print(f"[ERRO API {resp.status_code}] Verifique Token/Permissões: {resp.text}")
                ultimo_erro_api = time.time()
    except requests.exceptions.ConnectionError:
        if time.time() - ultimo_erro_api > 10:
            print("[AGUARDANDO HOLYRICS] Não foi possível conectar na API Local...")
            ultimo_erro_api = time.time()
    except Exception:
        pass
    return None

def limpar_texto(texto):
    if not texto:
        return ""
    texto = re.sub(r'<[^>]+>', ' ', str(texto))
    texto = texto.lower()
    texto = re.sub(r'[^\w\s]', ' ', texto)
    return " ".join(texto.split())

def extrair_texto_universal(info):
    texto_atual = ""
    vocabulario = set(PALAVRAS_CURTAS_BASE)
    slides = info.get("slides", [])
    slide_num = info.get("slide_number", 0)

    if isinstance(slides, list) and len(slides) > 0:
        for s in slides:
            if isinstance(s, dict):
                vocabulario.update(limpar_texto(s.get("text", "")).split())
            elif isinstance(s, str):
                vocabulario.update(limpar_texto(s).split())

        if 1 <= slide_num <= len(slides):
            item_slide = slides[slide_num - 1]
            if isinstance(item_slide, dict):
                texto_atual = item_slide.get("text", "")
            elif isinstance(item_slide, str):
                texto_atual = item_slide

    if not texto_atual:
        for chave in ["text", "slide_text", "current_slide", "lyrics", "content"]:
            if info.get(chave):
                texto_atual = str(info.get(chave))
                vocabulario.update(limpar_texto(texto_atual).split())
                break

    if not texto_atual and isinstance(info.get("slide"), dict):
        texto_atual = info["slide"].get("text", "")
        vocabulario.update(limpar_texto(texto_atual).split())

    return texto_atual, list(vocabulario)

def obter_dados_apresentacao():
    global aviso_sem_projecao
    dados = api_holyrics("GetCurrentPresentation", {"include_slides": True})
    if not dados or dados.get("status") != "ok":
        return None, "", "", []

    info = dados.get("data")
    if not info:
        if not aviso_sem_projecao:
            print("[AVISO] Nenhuma letra encontrada na API. Certifique-se de que a música está aberta no Holyrics.")
            aviso_sem_projecao = True
        return None, "", "", []

    aviso_sem_projecao = False
    item_id = str(info.get("id", info.get("title", "item")))
    slide_num = info.get("slide_number", 0)

    texto_bruto, vocabulario = extrair_texto_universal(info)
    texto_limpo = limpar_texto(texto_bruto)
    palavras = texto_limpo.split()

    if not palavras:
        return f"{item_id}_{slide_num}_vazio", item_id, "", vocabulario

    alvo = " ".join(palavras[-PALAVRAS_FINAIS:])
    return f"{item_id}_{slide_num}_{alvo}", item_id, alvo, vocabulario

def audio_callback(indata, frames, time_info, status):
    try:
        audio_queue.put_nowait(bytes(indata))
    except queue.Full:
        try:
            audio_queue.get_nowait()
            audio_queue.put_nowait(bytes(indata))
        except Exception:
            pass

print("Carregando modelo Vosk...")
model = Model(MODEL_PATH)
recognizer = KaldiRecognizer(model, SAMPLE_RATE)

print(f"Conectado em {HOLYRICS_IP}:{HOLYRICS_PORT} | Similaridade: {SIMILARIDADE_MINIMA}%")
print("Pronto! Aperte [F5] no Holyrics para iniciar a troca por voz (e [ESC] para pausar).")

try:
    with sd.RawInputStream(device=DEVICE_ID, samplerate=SAMPLE_RATE, blocksize=4000,
                           dtype='int16', channels=1, callback=audio_callback):
        while True:
            data = audio_queue.get()

            if not escuta_ativa:
                continue

            agora = time.time()
            if agora - ultimo_avanco < COOLDOWN_SEGUNDOS:
                continue

            slide_id, item_id, alvo, vocabulario = obter_dados_apresentacao()

            if item_id and item_id != ultimo_item_id and vocabulario:
                ultimo_item_id = item_id
                vocabulario_unicos = list(set(vocabulario))
                vocabulario_unicos.append("[unk]")
                recognizer = KaldiRecognizer(model, SAMPLE_RATE, json.dumps(vocabulario_unicos, ensure_ascii=False))
                print(f"\n[NOVA APRESENTAÇÃO] Vocabulário focado em {len(vocabulario_unicos)-1} palavras (incluindo curtas).")

            if slide_id != ultimo_slide_id:
                ultimo_slide_id = slide_id
                ultimo_log_voz = ""
                if alvo:
                    print(f"[SLIDE ATUAL] Aguardando final: '{alvo}'")
                recognizer.Reset()

            if not alvo:
                continue

            if recognizer.AcceptWaveform(data):
                res = json.loads(recognizer.Result())
                voz_capturada = res.get("text", "")
            else:
                res = json.loads(recognizer.PartialResult())
                voz_capturada = res.get("partial", "")

            voz_limpa = limpar_texto(voz_capturada.replace("[unk]", ""))
            if not voz_limpa:
                continue

            palavras_voz = voz_limpa.split()
            qtd_palavras_alvo = len(alvo.split())
            trecho_recente = " ".join(palavras_voz[-qtd_palavras_alvo:])

            if trecho_recente != ultimo_log_voz:
                ultimo_log_voz = trecho_recente
                pontuacao_preview = fuzz.ratio(alvo, trecho_recente)
                print(f"  [OUVINDO]: '{trecho_recente}' -> {pontuacao_preview}% (meta: {SIMILARIDADE_MINIMA}%)")

            if len(trecho_recente) < len(alvo) * 0.45:
                continue

            pontuacao = fuzz.ratio(alvo, trecho_recente)

            if pontuacao >= SIMILARIDADE_MINIMA:
                print(f">>> [AVANÇANDO] Alvo: '{alvo}' | Ouvido: '{trecho_recente}' ({pontuacao}%) <<<")
                api_holyrics("ActionNext")
                keyboard.press_and_release('right')
                ultimo_avanco = time.time()
                ultimo_log_voz = ""
                recognizer.Reset()

except KeyboardInterrupt:
    print("\nPrograma encerrado pelo usuário.")
except Exception as e:
    print(f"\n[ERRO INESPERADO]: {e}")
    input("Pressione ENTER para fechar...")
