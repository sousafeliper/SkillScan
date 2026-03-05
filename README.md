# 🔍 SkillScan | Inteligência Artificial na Análise de Talentos

O **SkillScan** é uma plataforma avançada de análise de perfis técnicos, desenvolvida como o **trabalho final da disciplina de Introdução à Programação** no Bacharelado em Inteligência Artificial da UFG.

O projeto foi concebido para transformar a forma como recrutadores e gestores de RH avaliam candidatos, utilizando o poder da IA para extrair métricas reais de produtividade e qualidade de código diretamente do **GitHub** e **GitLab**.

---

## 🎯 Proposta do Projeto

Diferente de uma análise de currículo tradicional, o SkillScan foca na evidência técnica. A ferramenta permite que empresas, recrutadores ou os próprios desenvolvedores (para autoavaliação) obtenham um relatório detalhado sobre competências, consistência de commits, complexidade de projetos e evolução técnica ao longo do tempo.

---

## ✨ Funcionalidades Principais

* **Análise Multi-Plataforma:** Integração profunda com as APIs do GitHub e GitLab para coleta de dados de repositórios, linguagens e atividades.
* **Inteligência Artificial (Gemini):** Utiliza o modelo Gemini para processar currículos em PDF e cruzar informações com o código real, gerando feedbacks qualitativos e notas de desempenho.
* **Sistema de Gamificação:** Implementação de um sistema de níveis e conquistas para incentivar o aprimoramento contínuo das competências dos colaboradores.
* **Monitoramento de Evolução:** Painel dedicado para acompanhar o crescimento técnico por período, ideal para planos de carreira e retenção de talentos.
* **Gestão de Candidatos & Funcionários:** Módulos separados para processos seletivos e para monitoramento interno de equipas.
* **Base de Dados na Nuvem:** Integração com o **Supabase** para armazenamento seguro de perfis, históricos de análise e dados de autenticação.

---

## 🛠️ Stack Tecnológica

* **Linguagem:** Python 3.13+
* **Framework Web:** Flask
* **IA & NLP:** Google Gemini API
* **Base de Dados:** Supabase
* **Integrações:** PyGithub, GitLab API e PyMuPDF (extração de texto de currículos)
* **Front-end:** HTML5, CSS3 (Custom Design) e Bootstrap

---

## ⚙️ Como Executar o SkillScan

### 1. Preparação do Ambiente

Clone o repositório e configure um ambiente virtual:

```bash
git clone https://github.com/sousafeliper/skillscan.git
cd skillscan
python -m venv venv
source venv/bin/activate  # Linux/Mac
# venv\Scripts\activate   # Windows

```

### 2. Instalação de Dependências

```bash
pip install -r requirements.txt

```

### 3. Configuração de Variáveis (Config.py)

Certifique-se de configurar as suas chaves de API no ficheiro `resume_analyzer_web/config.py`:

* `GEMINI_API_KEY`
* `GITHUB_TOKEN`
* `SUPABASE_URL` / `SUPABASE_KEY`

### 4. Iniciar a Aplicação

```bash
python resume_analyzer_web/app.py

```

Aceda em: `http://127.0.0.1:5000`

---

## 📂 Estrutura do Sistema

* `/core`: Motores de análise (Gemini, coletores de dados e extratores de PDF).
* `/db`: Utilitários de conexão e persistência com Supabase.
* `/templates`: Interface web completa, incluindo dashboards de monitoramento e histórico.
* `/static`: Ativos visuais e estilização personalizada.

---

## 👤 Autor

**Felipe Rodrigues de Sousa**

* **Matrícula:** 202504000
* **Bacharelado em Inteligência Artificial - UFG**
* **Disciplina:** Introdução à Programação (Prof. Leonardo Alves)

---

> *"SkillScan: Onde o código fala mais alto que o papel."*
