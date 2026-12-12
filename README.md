# Auditoria de Remoções — Gama Saúde

Painel para a equipe da Gama Saúde receber a Ficha SESAB, a Ficha de Remoção e o BDV, ler os campos sem inventar o que estiver ilegível, comparar a grafia com a SESAB, calcular os três trechos e só liberar **Pronto para envio** quando não houver bloqueio.

O deploy continua no Render com Docker, porta `${PORT:-8501}` e o limite de 512 MiB. `GEMINI_API_KEY` (padrão `gemini-flash-latest`, fallback `gemini-3.5-flash-lite`), `ANTHROPIC_API_KEY` e `GOOGLE_MAPS_API_KEY` seguem opcionais. Sem a chave do Google, o cálculo é uma estimativa OpenStreetMap/OSRM, sem trânsito, e a tela diz isso.

A base oficial é `Delfin Complexo Médico - Rua das Pitangueiras - Jardim Aeroporto, Lauro de Freitas - Bahia`.

## Acesso inicial

Troque estas senhas no primeiro uso. Os hashes ficam no banco; o README só documenta o primeiro acesso.

| Perfil | Login | Senha inicial |
|---|---|---|
| Funcionário | `funcionario` | `func12345` |
| Auditor | `auditor` | `audit12345` |
| Coordenação | `coordenacao` | `coord12345` |

A demonstração dentro do painel usa apenas dados inventados (Helena Martins Costa, UPA Fictícia do Litoral, Hospital Fictício da Orla).

## O que o fluxo cobre

- Leitura do PDF nativo pela API de visão, com recorte de uma página por vez em JPEG leve e criptografado.
- Checklist da coordenação: regra só entra em vigor depois de aprovada. Sem regra ativa, o selo é **Auditoria parcial** e **Pronto para envio** fica bloqueado.
- Comparação de grafia idêntica entre SESAB, ficha de remoção e cabeçalho do BDV.
- Carimbo ausente, ilegível ou incompleto.
- Rotas: menor distância, mais rápida e referência da coordenação. Sigla ambígua suspende o trecho.
- Tolerância inicial 0. Meia-noite, odômetro decrescente e permanência entram na conta.
- Pendência com mensagem objetiva. Confirmar, justificar ou reenviar não altera o valor lido. Versões anteriores do PDF permanecem cifradas.

# Auditoria de fichas de remoção — SESAB

Painel em português para a equipe de remoção conferir a ficha/BDV **antes** do envio ao faturamento e reduzir glosa. A base padrão é **GAMA LAURO DE FREITAS**.

O TARM entra com login, lê a ficha (Google Gemini, Anthropic, exemplo ou digitação), confere os campos, calcula os três trechos (Google Routes ou números do Maps) e roda as regras R1 a R9. O resultado fica no SQLite e no relatório mensal, com exportação CSV, Excel e PDF.

## Primeiro acesso

| | |
|---|---|
| Login | `admin` |
| Senha | `admin123` |
| Nome | Administrador TARM |

A senha inicial aparece na tela de login enquanto não for trocada. Troque em **Minha senha** assim que entrar. Novos TARMs são criados por um administrador (não há cadastro público).

## Rodar no Windows

1. Instale [Python 3.11 ou superior](https://www.python.org/downloads/windows/) e marque **Add python.exe to PATH**.
2. Copie a pasta do projeto para o computador.
3. Dê dois cliques em `rodar_windows.bat`.
   - O script cria `.venv`, instala o que está em `requirements.txt`, copia `.env.example` para `.env` se ainda não existir e abre o painel no navegador.
4. Entre com `admin` / `admin123` e troque a senha.
5. Para testar sem chave de API, em **Nova auditoria** use **Exemplo sem glosa** e **Exemplo com erros**.

A leitura de PDF usa `pdfplumber` (texto) e `pypdfium2` (página em PNG). Não é preciso instalar Poppler.

### Chaves, se for usar leitura automática e Google

Edite o arquivo `.env` na pasta do projeto:

```text
GEMINI_API_KEY=sua_chave
MODELO_GEMINI=gemini-flash-latest
PROVEDOR_VISAO=
ANTHROPIC_API_KEY=
MODELO_VISAO=claude-sonnet-4-6
GOOGLE_MAPS_API_KEY=sua_chave
```

- `GEMINI_API_KEY`: leitura da ficha pelo Google AI Studio (cota gratuita). A chave vai no header `x-goog-api-key`, nunca na URL. Se ela existir, o Gemini é o provedor automático, mesmo com `ANTHROPIC_API_KEY` também preenchida.
- `MODELO_GEMINI`: padrão `gemini-flash-latest`. O id `gemini-2.5-flash` não atende chave nova (404); o painel troca por `gemini-3.5-flash-lite`. Um 404 de qualquer outro modelo também cai nesse substituto.
- `PROVEDOR_VISAO`: `gemini`, `anthropic` ou vazio. Vazio escolhe Gemini quando `GEMINI_API_KEY` existe e, se não existir, a Anthropic.
- `ANTHROPIC_API_KEY`: alternativa. Sem nenhuma das duas chaves, o painel segue em demonstração e digitação manual.
- `MODELO_VISAO`: opcional, só para a Anthropic. Se estiver preenchida, prevalece sobre `config.json`. O id antigo `claude-sonnet-4-5` foi aposentado na API; o painel usa `claude-sonnet-4-6`.
- `GOOGLE_MAPS_API_KEY`: opcional. Com ela, o cálculo usa a Routes API do Google (trânsito de agora). Sem ela, o botão **Calcular rota (gratuito)** usa OpenStreetMap (Nominatim para achar o endereço e OSRM para KM e minutos), sem trânsito em tempo real. O link do Google Maps continua ao lado para conferência. Coordenadas `lat,lng` não passam pelo Nominatim. O nome fantasia `GAMA LAURO DE FREITAS`, se o mapa não reconhecer, usa a coordenada editável em `config.json` (`base_padrao`).

Reinicie o `rodar_windows.bat` depois de salvar o `.env`.

O endereço padrão da base é o Delfin Complexo Médico, na Rua das Pitangueiras, Jardim Aeroporto, Lauro de Freitas. Ele fica em `config.json` e pode ser trocado em **Administração**. Com a LGPD confirmada, **Auditar ficha automaticamente** lê a ficha, calcula Base → Origem, Origem → Destino e Destino → Base, e roda as regras. O panorama BDV × mapa aparece no topo.

## Uso no dia a dia

1. **Nova auditoria** — envie o PDF, JPG ou PNG da ficha.
2. Leia o aviso de LGPD. A leitura pelo Google Gemini ou pela Anthropic só ocorre se o TARM marcar a confirmação. Exemplos e digitação manual não enviam a ficha.
3. Para a regra R4, selecione uma referência já cadastrada, preencha os quatro campos ou anexe o segundo documento da SESAB.
4. Confira os campos com ⚠️ (vazios ou incertos). Corrija e, se a leitura estiver certa, limpe a lista de campos incertos.
5. Calcule **base × origem**, **origem × destino** e **destino × base**, ou informe KM e minutos no modo manual. Há um link para abrir o trecho no Google Maps.
6. **Auditar ficha**. Cada erro mostra regra, trecho, campo, problema e o que corrigir.
7. **Salvar auditoria**. O histórico entra no **Relatório mensal** (CSV com `;` e BOM, Excel e PDF).

Tolerâncias, permanência máxima (30 minutos), retenção dos arquivos e o nome da base ficam em `config.json` e podem ser alterados em **Administração**.

## Testes

```bash
python -m pip install -r requirements.txt
python -m pytest
```

A suíte cobre R1–R9, tolerâncias, meia-noite, SQLite, expurgo, CSV, Excel, PDF e a leitura dos PDFs de `exemplos/` sem rede.

Para regenerar os PDFs de exemplo:

```bash
python scripts/gerar_pdfs_exemplo.py
```

## Publicar online

O SQLite fica na pasta `data/` (ou em `AUDITORIA_DATA_DIR`). No Streamlit Community Cloud o disco é efêmero: o histórico some quando o app reinicia. Para uso real, use Render, Railway ou um VPS com volume persistente.

### Streamlit Community Cloud

1. Publique o repositório (GitHub público ou privado conectado à conta).
2. Em [share.streamlit.io](https://share.streamlit.io), crie o app com arquivo principal `app.py`.
3. Em **Secrets**, cole:

```toml
GEMINI_API_KEY = "..."
MODELO_GEMINI = "gemini-flash-latest"
PROVEDOR_VISAO = ""
ANTHROPIC_API_KEY = "..."
GOOGLE_MAPS_API_KEY = "..."
MODELO_VISAO = "claude-sonnet-4-6"
```

4. O `requirements.txt` já lista as dependências. Não há pacote de sistema: o PDF não depende de Poppler.

### Render (plano gratuito, Docker)

1. No Render, crie um **Web Service** com runtime **Docker**. O `render.yaml` já descreve esse serviço (`plan: free`).
2. O `Dockerfile` escuta em `${PORT:-8501}`. O Render injeta `PORT` (por exemplo `10000`) e o processo usa esse valor.
3. Variáveis: `GEMINI_API_KEY`, `MODELO_GEMINI` (padrão `gemini-flash-latest`), `PROVEDOR_VISAO` (vazio = automático), `ANTHROPIC_API_KEY`, `GOOGLE_MAPS_API_KEY` e, se quiser, `MODELO_VISAO` (padrão `claude-sonnet-4-6`). O PDF de até 16 MB segue inteiro para a API; o servidor não renderiza as páginas.
4. O plano gratuito não tem disco persistente. O banco volta ao estado inicial a cada deploy. Para guardar as auditorias, use um plano com disco em `/app/data` e `AUDITORIA_DATA_DIR=/app/data`.

No Railway, o `Procfile` também usa `$PORT`. O mesmo aviso de disco vale se o volume não estiver montado.

### VPS Linux com Docker e HTTPS

Na pasta do projeto, com `.env` já preenchido:

```bash
docker compose up -d --build
```

O painel fica em `http://servidor:8501`. O volume `auditoria_data` guarda o SQLite e os arquivos.

Para HTTPS, use o Nginx de `deploy/nginx.conf.exemplo` (ele encaminha WebSocket, que o Streamlit precisa) e o certificado do Let's Encrypt:

```bash
sudo apt install nginx certbot python3-certbot-nginx
sudo certbot --nginx -d auditoria.exemplo.com.br
```

Ajuste o domínio no arquivo de exemplo, copie para `/etc/nginx/sites-available/` e recarregue o Nginx. O contentor escuta só em `127.0.0.1:8501` se você alterar o `ports` do compose para `"127.0.0.1:8501:8501"`.

## O que cada regra olha

| Regra | Conferência |
|---|---|
| R1 | Carimbo do médico na origem e no destino precisa estar legível. |
| R2 | Carimbo de outro profissional no campo do médico é erro, salvo e-mail da SESAB autorizando. |
| R3 | Datas em `dd/mm/aaaa` (exemplo `26/03/2026`), inclusive nos horários do BDV. |
| R4 | Paciente, idade, origem e destino idênticos à referência da SESAB. |
| R5 | A rota adotada de cada trecho é a de menor KM **e** a de menor tempo, ou há justificativa. |
| R6 | KM do hodômetro igual ao do Maps, na tolerância. KM fora da faixa exige rota justificada que bata com o hodômetro. |
| R7 | Tempo a mais que o Maps é glosa sem justificativa de intercorrência. Tempo a menos passa. |
| R8 | Permanência na origem e no destino até 30 minutos, ou justificativa da equipe. |
| R9 | Campos obrigatórios, hodômetro que não diminui, horários em ordem, rasura e leitura incerta. |

Trechos: (1) base × origem, (2) origem × destino, (3) destino × base.

## Suposições conservadoras

Quando a regra ou o dado é ambíguo, o sistema aponta o erro. Estas são as decisões fixadas no código:

1. Campo ausente ou `null` não é tratado como “está certo”. Se a regra precisa dele para aprovar, há erro.
2. O carimbo da R1 só passa com `legivel` exatamente verdadeiro. `false` e `null` são erro.
3. A exceção da R2 só vale com `email_autorizacao_sesab` exatamente verdadeiro. `null` não é autorização. Se não der para saber de quem é o carimbo, a R2 aponta erro.
4. A R3 exige dia e mês com dois dígitos, ano com quatro e data que exista no calendário. `26/03/26`, `26/3/2026` e `31/02/2026` são erro. O sistema não completa o século.
5. A virada de meia-noite só vale com a data do dia seguinte (`26/03/2026 23:50` → `27/03/2026 00:10`). Um horário que “volta” no mesmo dia não ganha 24 horas automáticas.
6. A R4 ignora acentos, maiúsculas/minúsculas e sequências de espaço em branco (espaço e tabulação). Não ignora hífen, pontuação, artigo, abreviação nem a palavra “anos”. `67` e `67 anos` são diferentes. A idade é texto, não número.
7. Sem referência da SESAB, os quatro campos da R4 são erro.
8. A R5 compara KM e minutos de forma estrita: empate não é “alternativa melhor”. Sem rota calculada, é erro. Se houver várias rotas e nenhuma marcada, é erro de seleção. Havendo uma única opção, ela é a rota adotada.
9. Depois do cálculo do Google, a rota de **menor KM** é pré-selecionada. Se ela não for também a de menor tempo, a R5 pede justificativa.
10. A referência de KM e de tempo, quando a rota adotada está marcada, é essa rota. Se houver várias e nenhuma marcada, usam-se o menor KM e o menor tempo (o caso que mais exige justificativa).
11. Tolerância de KM padrão: diferença = KM do BDV − KM de referência. Passa se estiver entre **−0,5** e **0,0**, inclusive. `0,51` km a menos ou `0,01` km a mais é erro.
12. KM fora da tolerância só passa com texto da rota percorrida **e** `km_rota_justificada` dentro da mesma tolerância em relação ao hodômetro.
13. Tempo a menos ou igual ao Maps passa. Tempo a mais passa só com texto de intercorrência. A tolerância extra de minutos vem de `tolerancia_minutos_mais` e o padrão é zero.
14. Se o TARM informou os minutos da rota justificada **e** descreveu essa rota, a R7 usa esses minutos como referência (o tempo do trajeto que foi justificado na R6), não o tempo da rota mais curta.
15. O sistema não julga se o texto da justificativa é convincente. Ele exige que exista texto e, na R6, que o número bata. A justificativa fica gravada para uma pessoa revisar.
16. Permanência “até 30 minutos” inclui os 30 exatos. 31 minutos sem texto é erro. Vale para origem e destino.
17. Rasura `null` é erro: não se presume ficha limpa. Cada item de `campos_incertos` é erro da R9 até o TARM conferir e apagar o item.
18. O hodômetro dos seis pontos não pode diminuir. Os horários completos precisam estar em ordem cronológica.
19. Com `GOOGLE_MAPS_API_KEY`, a API de rotas usa o trânsito de agora (`departureTime` alguns minutos à frente), com `TRAFFIC_AWARE` e `computeAlternativeRoutes`. Sem a chave, o mesmo botão consulta o OSRM (OpenStreetMap), que não tem trânsito em tempo real: a primeira rota é a principal e a segunda, se vier, entra como alternativa para R5, R6 e R8. Nenhuma das duas reconstrói o trânsito da hora real da remoção. Para aquela hora, o TARM usa o modo manual com os números que viu no Maps.
20. A leitura sem API não inventa campo: ou recupera o bloco dos PDFs de exemplo, ou lê rótulos explícitos. Foto sem texto fica em branco para digitação.
21. A visão (Google Gemini ou Anthropic) devolve JSON. Valor com tipo inesperado vira `null` e entra em `campos_incertos`. Número inteiro na idade vira texto (`67` → `"67"`), porque esse valor foi lido, não inventado.
22. Contas novas só são criadas por um administrador.
23. O expurgo apaga PDF e imagem depois de `retencao_arquivos_dias` (padrão 90; roda no máximo uma vez por dia e também pelo botão). O registro da auditoria permanece, porque o relatório precisa dele.
24. Qualquer TARM autenticado vê o relatório da base. É ferramenta interna da empresa, não portal do paciente.
25. Log de operação leva id, status e TARM. Não leva nome de paciente, idade nem conteúdo da ficha. Exportação CSV/Excel prefixa `=` para não virar fórmula.
26. O fuso é `America/Bahia` (UTC−3, sem horário de verão). No Windows isso depende do pacote `tzdata`, já listado em `requirements.txt`. Se o fuso não existir, o sistema usa UTC−3 fixo.

## LGPD

- Login com PBKDF2-HMAC-SHA256 (600.000 iterações no `config.json`; o número fica gravado em cada usuário).
- Chaves só em ambiente, `.env` ou secrets do Streamlit. Não há chave no código nem no `config.json`.
- Aviso e confirmação antes de enviar a ficha ao Google Gemini ou à Anthropic. O texto cita o provedor ativo.
- Sair da sessão apaga os dados da ficha que estavam na tela.
- Arquivos enviados são apagados no prazo. O relatório operacional (incluindo o nome do paciente necessário ao faturamento) permanece no SQLite até alguém excluir a auditoria.

## Estrutura

```text
app.py                 painel Streamlit
config.json            tolerâncias, base, retenção, modelo
src/auth.py            hash e validação de senha
src/db.py              SQLite e migração automática
src/visao.py           Google Gemini e Anthropic
src/rotas.py           Google Routes, OpenStreetMap/OSRM e modo manual
src/regras/            R1 a R9, uma função por regra
src/relatorios.py      indicadores
src/exportacao.py      CSV, Excel e PDF
src/lgpd.py            expurgo
ui/                    telas
exemplos/              ficha certa e ficha com erro (JSON e PDF)
rodar_windows.bat      atalho do Windows
Dockerfile             imagem para VPS, Render ou Railway
```

## Licença das fontes

Os PDF usam DejaVu Sans, redistribuída em `assets/fonts/` com o texto de copyright em `assets/fonts/DEJAVU-COPYRIGHT.txt`.
