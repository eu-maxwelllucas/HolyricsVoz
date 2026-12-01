# Holyrics Voz — Troca Automática de Slides por Voz

Script em Python utilizando **Vosk** (reconhecimento de voz offline) integrado à **API Local do Holyrics** para avançar slides automaticamente conforme o cantor termina cada estrofe.

## Recursos
- Reconhecimento de voz 100% offline (sem depender de internet no culto).
- Vocabulário dinâmico focado na letra da música atual para evitar erros.
- Ativação automática ao iniciar apresentação (**F5**) e pausa ao encerrar (**ESC**).
- Seleção manual de microfone via `config.ini` (ideal para notebooks plugados na mesa de som).

## Como Instalar e Usar
1. Instale as dependências:
   ```bash
   pip install -r requirements.txt
   ```
2. Baixe o modelo em português **`vosk-model-small-pt-0.3`** no [site oficial do Vosk](https://alphacephei.com), extraia e renomeie a pasta para `model` na raiz do projeto.
3. Renomeie `config.example.ini` para `config.ini` e insira o **Token** da API Local do seu Holyrics.
4. Execute `python HolyricsVoz.py` (ou gere o `.exe` com PyInstaller).
