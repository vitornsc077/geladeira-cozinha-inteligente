# Geladeira & Cozinha Inteligente

Sistema web completo e responsivo (**Mobile-First**) em **Python + Flask**, projetado para ser aberto diretamente no navegador do celular (e no computador). O usuário fotografa os ingredientes da geladeira ou bancada, a Inteligência Artificial do **Google Gemini** identifica os alimentos e sugere receitas completas ou quase completas, salvando o histórico de receitas preparadas no banco de dados.

---

## Principais Recursos

- **Autenticação completa:** tela inicial com verificação de conta (**Já tenho conta** / **Não tenho conta**), cadastro com hash seguro de senhas (`werkzeug.security`) e sessões protegidas (`Flask-Login`).
- **Banco de Dados SQLite + SQLAlchemy:** persistência real de usuários (`User`) e histórico de receitas preparadas (`HistoricoReceita`).
- **Câmera do Celular + Galeria:** captura direta pela câmera traseira (`capture="environment"`), seleção alternativa pela galeria, pré-visualização imediata e indicador de carregamento enquanto a IA analisa.
- **Processamento de Imagem com Pillow:** validação de formato, correção automática de rotação EXIF de celulares, conversão RGB e redimensionamento proporcional para envio rápido.
- **Análise Multimodal com Google Gemini (`google-genai`):** identificação de alimentos e geração estruturada em JSON via Pydantic (`gemini-4-hydrogen`), separando:
  - **Fluxo "Deu errado":** aviso claro quando não há alimentos legíveis ou faltam insumos mínimos, com botão **Tentar Novamente**.
  - **Fluxo "Deu certo":** lista de itens identificados, **Receitas Possíveis** no topo, **Faltam Poucas Coisas** (1 a 3 itens destacados) mais embaixo, e botão **Marcar como feita** em cada receita.
- **Histórico de Receitas:** lista de todas as receitas feitas com nome, data/hora, ingredientes, busca rápida e modal interativo com o modo de preparo completo e checklist de ingredientes.

---

## Estrutura de Pastas

```text
.
├── app.py                     # Ponto de entrada Flask + exibição do IP Wi-Fi local
├── config.py                  # Configurações da aplicação (.env, SQLite, uploads)
├── models.py                  # Modelos SQLAlchemy: User e HistoricoReceita
├── routes/
│   ├── __init__.py
│   ├── auth.py                # Rotas de início, login, cadastro e logout
│   └── cozinha.py             # Rotas da tela do sistema, câmera/IA, API e histórico
├── services/
│   ├── __init__.py
│   ├── image_service.py       # Tratamento/redimensionamento de fotos com Pillow
│   └── gemini_service.py      # Integração multimodal estruturada com google-genai
├── utils/
│   ├── __init__.py
│   └── network.py             # Detecção automática do IP local na rede Wi-Fi
├── templates/
│   ├── base.html              # Layout Mobile-First com Tailwind CSS e navegação inferior
│   ├── auth.html              # Tela inicial (Login e Cadastro)
│   ├── sistema.html           # Tela do Sistema (saudação + 2 funções principais)
│   ├── identificar.html       # Câmera/Galeria, preview, loading, sucesso e erro
│   └── historico.html         # Histórico de receitas já feitas + modal de preparo
├── static/
│   ├── css/custom.css         # Estilos complementares e animações mobile
│   └── js/app.js              # Preview de foto, loading, AJAX e modal de receitas
├── tests/
│   └── test_app.py            # Testes automatizados do fluxo completo
├── requirements.txt
├── .env.example
└── README.md
```

---

## Passo a Passo para Executar

### 1. Pré-requisitos
- **Python 3.11+** instalado.
- Uma chave de API gratuita ou paga do Google Gemini: gere em [Google AI Studio](https://aistudio.google.com/apikey).

### 2. Criar e ativar o ambiente virtual

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Instalar as dependências
```bash
pip install -r requirements.txt
```

### 4. Configurar as variáveis de ambiente
Copie o arquivo `.env.example` para `.env` e preencha sua chave do Gemini e uma `SECRET_KEY`:

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**Linux / macOS:**
```bash
cp .env.example .env
```

Edite o `.env`:
```env
GEMINI_API_KEY=AIzaSy...sua_chave_real...
SECRET_KEY=coloque_aqui_uma_frase_secreta_bem_longa_e_aleatoria
GEMINI_MODEL=gemini-4-hydrogen
```

### 5. Iniciar o servidor
```bash
python app.py
```

Ao iniciar, o terminal imprimirá automaticamente os links de acesso:
```text
================================================================
  GELADEIRA & COZINHA INTELIGENTE — SERVIDOR INICIADO
================================================================
  Computador (local):  http://127.0.0.1:5000
  Celular (Wi-Fi):     http://192.168.X.X:5000
----------------------------------------------------------------
```

---

## Como Abrir no Navegador do Celular

### Opção A — Pela mesma rede Wi-Fi (mais rápida)
1. Conecte o computador e o celular na **mesma rede Wi-Fi**.
2. Inicie o servidor com `python app.py`.
3. Digite no navegador do celular (Chrome ou Safari) o link exibido em **`Celular (Wi-Fi): http://<IP_DO_PC>:5000`**.
4. **Windows Firewall:** se o celular não conseguir abrir a página, libere a porta `5000` no Firewall do Windows (ao executar pela primeira vez, clique em *"Permitir acesso"* em redes privadas).

### Opção B — Acesso Externo com HTTPS via `ngrok` (recomendado fora do Wi-Fi ou para HTTPS)
Alguns celulares ou redes corporativas bloqueiam conexões HTTP locais, ou você pode querer acessar de fora de casa usando **HTTPS**:

1. Crie uma conta gratuita e instale o [ngrok](https://ngrok.com/download).
2. Configure seu token (uma única vez):
   ```bash
   ngrok config add-authtoken SEU_TOKEN_NGROK
   ```
3. Com o servidor Flask rodando (`python app.py`), abra **outro terminal** e execute:
   ```bash
   ngrok http 5000
   ```
4. O `ngrok` exibirá uma URL pública segura do tipo `https://xxxx-xx-xx.ngrok-free.app`.
5. Abra esse link HTTPS diretamente no navegador do seu celular (funciona no 4G/5G ou em qualquer Wi-Fi).

---

## Executando os Testes Automatizados

```bash
pytest -v
```
