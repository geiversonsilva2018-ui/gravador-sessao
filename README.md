# Gravador de Sessão Acessível

Interface acessível em Streamlit para gravação, transcrição e exportação de sessões terapêuticas, com anonimização orientada à LGPD.

## Funcionalidades

- Gravação de áudio direto no navegador ou upload de arquivo (mp3, wav, m4a, aac)
- Divisão automática de áudios longos em trechos (limite de 2 horas)
- **Transcrição 100% local e gratuita** (Whisper via faster-whisper) com timestamps — sem chave, sem custo
- Processamento por IA: organização de falas [Terapeuta]/[Paciente], correção de texto, anonimização LGPD e resumo clínico (via provedor gratuito Groq)
- Edição do texto antes da exportação
- Exportação em PDF (WeasyPrint) e TXT, e envio para o WhatsApp
- Consentimento LGPD obrigatório antes do processamento

## Instalação

```bash
pip install -r requirements.txt
```

Sistemas Linux precisam de `ffmpeg` e das bibliotecas do WeasyPrint:

```bash
sudo apt-get install -y ffmpeg libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libcairo2 libgdk-pixbuf-2.0-0
```

Na primeira execução, o app baixa o modelo Whisper local (~150 MB) automaticamente.

## Configuração (100% gratuita)

Edite `.streamlit/secrets.toml`:

1. **Transcrição**: já funciona por padrão (Whisper local, sem chave). Ajuste o modelo com `USER_WHISPER_MODELO` (`tiny`, `base`, `small`).
2. **Resumo clínico (grátis)**: crie uma conta gratuita em https://console.groq.com, gere uma API Key (começa com `gsk_`) e cole em:
   ```toml
   USER_OPENAI_API_KEY = "sua-chave-groq-aqui"
   USER_OPENAI_BASE_URL = "https://api.groq.com/openai/v1"
   USER_OPENAI_MODELO_GPT = "llama-3.3-70b-versatile"
   ```

Sem chave configurada, o app ainda transcreve e exporta normalmente (PDF, TXT, WhatsApp); apenas o resumo clínico fica desativado.

## Execução

```bash
streamlit run app.py
```

Abrir no navegador: http://localhost:8501

## Publicação gratuita no Streamlit Community Cloud

O app fica acessível no celular por um link fixo (https://seu-app.streamlit.app), sem custo.

1. **Criar repositório no GitHub** (github.com → New repository → público, sem README). Copie a URL do repositório.
2. **Enviar o código** (no computador ou aqui no ambiente):
   ```bash
   git remote add origin https://github.com/SEU_USUARIO/SEU_REPO.git
   git add .
   git commit -m "App gravador de sessão"
   git push -u origin main
   ```
3. **Publicar** (https://share.streamlit.io ou botão "Deploy" no site do Streamlit):
   - Entre com a conta GitHub
   - Selecione o repositório e clique em "Deploy"
   - O arquivo `app.py` e `packages.txt` são detectados automaticamente
4. **Configurar a chave gratuita do Groq** no painel do Streamlit:
   - No app publicado, acesse "Manage app" → "Settings" → "Secrets"
   - Cole o conteúdo de `.streamlit/secrets.example.toml` (sem as chaves em branco) e informe `USER_OPENAI_API_KEY = "sua-chave-groq-aqui"`
   - Salve e o app reinicia
5. **Usar no celular**: abra o link publicado e, se quiser, "Adicionar à tela inicial".

> Nota sobre o plano gratuito: o app "dorme" após ~3 dias sem uso e a primeira transcrição após acordar demora um pouco (baixa o modelo Whisper novamente). Se estiver lento, troque `USER_WHISPER_MODELO` para `"tiny"`.

## Observação

- A transcrição é local; apenas o texto é enviado ao provedor de IA do resumo (Groq), se configurado.
- Obtenha o consentimento do paciente antes de processar sessões, conforme a LGPD.
