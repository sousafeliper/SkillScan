# --- Imports da Biblioteca Padrão ---
import os
import asyncio
import logging
import json
import re
import base64
from datetime import datetime, timezone
from io import BytesIO

# --- Imports de Terceiros ---
import flask
from flask import request, jsonify, render_template, redirect, url_for, flash, session, Response
from werkzeug.utils import secure_filename
from xhtml2pdf import pisa

# --- Imports da Aplicação Local ---
from .config import (
    GITHUB_API_TOKEN,
    GITLAB_API_TOKEN,
    GEMINI_API_KEY,
    supabase_client,
    PROJECT_ROOT_UPLOAD_FOLDER,
    FLASK_SECRET_KEY
)
from .core import github_collector, gitlab_collector, gemini_analyzer, pdf_extractor
from .core.helpers import get_username_from_link, sanitize_filename
from .auth import login_required, auth_bp
from .db.supabase_utils import save_analysis_to_supabase_db # Supondo que esta função esteja aqui
from .core.tasks import processar_avaliacao_tecnica_task

# --- Configuração de Logging e App Flask ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                    handlers=[logging.StreamHandler()])
logger = logging.getLogger(__name__)

app = flask.Flask(__name__)
app.secret_key = FLASK_SECRET_KEY
app.config['UPLOAD_FOLDER'] = PROJECT_ROOT_UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

app.register_blueprint(auth_bp)


# --- Context Processor ---
@app.context_processor
def inject_global_vars():
    """Injeta variáveis globais nos templates."""
    return {'current_year': datetime.now().year}


# ===================================================================
# --- ROTAS DA APLICAÇÃO ---
# ===================================================================

@app.route('/')
@login_required
def index():
    return redirect(url_for('primeira_analise'))


@app.route('/primeira_analise')
@login_required
def primeira_analise():
    user_id = session['user']['id']
    try:
        funcionarios_response = supabase_client.table('funcionarios').select('profile_url').eq('user_id',
                                                                                              user_id).execute()
        urls_funcionarios = [func['profile_url'] for func in
                             funcionarios_response.data] if funcionarios_response.data else []

        analises_response = supabase_client.table('analises').select('*').eq('user_id', user_id).order('data_analise',
                                                                                                       desc=True).execute()

        candidatos_recentes = {}
        if analises_response.data:
            for analise in analises_response.data:
                if analise['profile_url'] not in urls_funcionarios:
                    if analise['profile_url'] not in candidatos_recentes:
                        analise['data_analise_fmt'] = datetime.fromisoformat(analise['data_analise']).strftime(
                            '%d/%m/%Y %H:%M')
                        candidatos_recentes[analise['profile_url']] = analise

        lista_candidatos = list(candidatos_recentes.values())

    except Exception as e:
        logger.error(f"Erro ao carregar dados para Primeira Análise: {e}", exc_info=True)
        flash("Não foi possível carregar a lista de candidatos.", "error")
        lista_candidatos = []

    return render_template('primeira_analise.html', candidatos=lista_candidatos)


@app.route('/historico')
@login_required
def historico():
    user_id = session['user']['id']
    try:
        funcionarios_resp = supabase_client.table('funcionarios').select('profile_url').eq('user_id', user_id).execute()
        urls_funcionarios = {func['profile_url'] for func in funcionarios_resp.data} if funcionarios_resp.data else set()

        analises_resp = supabase_client.table('analises').select('*').eq('user_id', user_id).order('data_analise',
                                                                                                   desc=True).execute()

        # --- LÓGICA PARA FILTRAR APENAS A ANÁLISE MAIS RECENTE ---
        latest_analyses_dict = {}
        if analises_resp.data:
            for analise in analises_resp.data:
                profile_url = analise.get('profile_url')

                if profile_url and profile_url not in latest_analyses_dict:
                    # Adiciona a etiqueta 'Funcionário' ou 'Candidato'
                    if analise['profile_url'] in urls_funcionarios:
                        analise['type'] = 'Funcionário'
                    else:
                        analise['type'] = 'Candidato'

                    analise['data_analise_fmt'] = datetime.fromisoformat(analise['data_analise']).strftime(
                        '%d/%m/%Y %H:%M')
                    latest_analyses_dict[profile_url] = analise

        # Converte o dicionário de análises mais recentes de volta para uma lista
        analyses_to_display = list(latest_analyses_dict.values())

        # Prepara dados para o gráfico com base na lista filtrada
        chart_labels = [item['nome'] for item in reversed(analyses_to_display[:10])]
        chart_data = [item['nota_qualidade'] for item in reversed(analyses_to_display[:10])]

        return render_template('historico.html', analyses=analyses_to_display, chart_labels=json.dumps(chart_labels),
                               chart_data=json.dumps(chart_data))

    except Exception as e:
        logger.error(f"Erro ao buscar histórico de análises: {e}", exc_info=True)
        flash("Erro ao carregar o histórico de análises.", "error")
        return render_template('historico.html', analyses=[], chart_labels=json.dumps([]), chart_data=json.dumps([]))

@app.route('/monitoramento')
@login_required
def monitoramento():
    user_id = session['user']['id']
    try:

        response = supabase_client.table('funcionarios').select(
            'id, nome, profile_url, last_analysis_id, analises:last_analysis_id(nota_qualidade, comentario_ia)'
        ).eq('user_id', user_id).order('id', desc=True).execute()

        funcionarios_para_exibir = []
        if response.data:
            for func in response.data:
                if func.get('analises'):
                    func['nota_qualidade'] = func['analises'].get('nota_qualidade', 0)
                    func['comentario_ia'] = func['analises'].get('comentario_ia', 'Nenhum comentário encontrado.')
                else:
                    func['nota_qualidade'] = 0
                    func['comentario_ia'] = 'Nenhuma análise vinculada a este funcionário.'
                funcionarios_para_exibir.append(func)

        # Ordena os funcionários pela nota de qualidade
        funcionarios_ranqueados = sorted(funcionarios_para_exibir, key=lambda x: x.get('nota_qualidade', 0),
                                         reverse=True)

        return render_template('monitoramento.html', funcionarios=funcionarios_ranqueados)

    except Exception as e:
        logger.error(f"Erro ao buscar dados de monitoramento para user {user_id}: {e}", exc_info=True)
        flash("Erro ao carregar os dados de monitoramento.", "error")
        return render_template('monitoramento.html', funcionarios=[])
@app.route('/monitoramento/cadastrar', methods=['GET', 'POST'])
@login_required
def cadastrar_funcionario():
    if request.method == 'POST':
        user_id = session['user']['id']
        nome = request.form.get('nome').strip()
        # CORREÇÃO AQUI: Mudado de 'profile_url' para 'github_url' para corresponder ao HTML
        profile_url = request.form.get('github_url').strip()

        if not nome or not profile_url:
            flash("Nome e URL do perfil são obrigatórios.", "error")
            return render_template('cadastrar_funcionario.html')
        if "github.com/" not in profile_url and "gitlab.com/" not in profile_url:
            flash("Por favor, insira uma URL do GitHub ou GitLab válida.", "error")
            return render_template('cadastrar_funcionario.html', nome=nome, profile_url=profile_url)

        try:
            response = supabase_client.table('funcionarios').insert(
                {'nome': nome, 'profile_url': profile_url, 'user_id': user_id}).execute()
            if response.data:
                flash(f"Funcionário '{nome}' cadastrado com sucesso!", "success")
                return redirect(url_for('monitoramento'))
            else:
                error_info = response.error
                if error_info and 'duplicate key value' in error_info.message:
                    flash(f"Erro: Você já cadastrou um funcionário com a URL '{profile_url}'.", "error")
                else:
                    flash("Ocorreu um erro ao cadastrar o funcionário.", "error")
                    logger.error(f"Erro Supabase ao cadastrar funcionário: {error_info}")
                return render_template('cadastrar_funcionario.html', nome=nome, profile_url=profile_url)
        except Exception as e:
            logger.error(f"Erro ao cadastrar funcionário no Supabase para user {user_id}: {e}", exc_info=True)
            flash("Erro de comunicação com o banco de dados.", "error")
            return render_template('cadastrar_funcionario.html', nome=nome, profile_url=profile_url)

    return render_template('cadastrar_funcionario.html')



@app.route('/profile')
@login_required
def profile():
    user_data = session.get('user', {})
    user_email = user_data.get('email', 'email@exemplo.com')

    user_data_placeholder = {
        "name": "Usuário Logado",
        "email": user_email,
        "plan": {
            "name": "Plano Premium Mensal",
            "details": "Acesso ilimitado a todas as funcionalidades, incluindo análises detalhadas, histórico completo e suporte prioritário."
        }
    }

    return render_template('profile.html', user_data=user_data_placeholder)


async def save_analysis_to_supabase_db(candidate_data_to_save: dict, user_id: str):
    if not supabase_client:
        logger.error("Cliente Supabase não inicializado.")
        return None

    candidate_data_to_save['user_id'] = user_id
    candidate_data_to_save['data_analise'] = datetime.now(timezone.utc).isoformat()
    if 'linguagens' not in candidate_data_to_save:
        candidate_data_to_save['linguagens'] = []

    analysis_id = None
    try:
        # Salva a análise na tabela 'analises'
        response = await asyncio.to_thread(
            lambda: supabase_client.table('analises').insert(candidate_data_to_save).execute()
        )

        if response.data:
            analysis_id = response.data[0]['id']
            logger.info(f"Análise para '{candidate_data_to_save.get('nome')}' salva com ID: {analysis_id}")

            # Agora, tenta encontrar um funcionário correspondente
            # ===== CORREÇÃO AQUI: Removido o .single() =====
            func_response = await asyncio.to_thread(
                lambda: supabase_client.table('funcionarios').select('id').eq('profile_url',
                                                                              candidate_data_to_save['profile_url']).eq(
                    'user_id', user_id).execute()
            )

            # Se um funcionário for encontrado (a lista não estará vazia), atualiza-o
            if func_response.data:
                funcionario_id = func_response.data[0]['id']
                await asyncio.to_thread(
                    lambda: supabase_client.table('funcionarios').update({'last_analysis_id': analysis_id}).eq('id',
                                                                                                               funcionario_id).execute()
                )
                logger.info(f"Funcionário com ID {funcionario_id} atualizado com o novo ID de análise {analysis_id}.")

    except Exception as e:
        logger.error(f"Exceção ao salvar dados no Supabase para '{candidate_data_to_save.get('nome')}': {e}",
                     exc_info=True)
        # Retornamos o ID da análise mesmo que a vinculação ao funcionário falhe,
        # para que o resto do processo possa continuar.
        return analysis_id

    return analysis_id

@app.route('/analyze', methods=['POST'])
async def analyze_profile_route():
    user_id = session.get('user', {}).get('id')
    if not user_id:
        flash("Sua sessão expirou. Por favor, faça login novamente.", "error")
        return redirect(url_for('auth.login'))

    if not (GITHUB_API_TOKEN and GITLAB_API_TOKEN and GEMINI_API_KEY):
        flash("Erro de configuração de chaves de API no servidor.", "error")
        return redirect(url_for('primeira_analise'))

    # --- 1. Coleta e Validação de Dados do Formulário ---
    platform_from_form = request.form.get('platform', 'github').strip()
    username_from_input = request.form.get('username', '').strip()
    candidate_name_from_form = request.form.get('candidate_name', '').strip()
    user_gemini_prompt_template_for_repo = request.form.get("gemini_prompt")

    if not candidate_name_from_form:
        flash("O nome do candidato é obrigatório.", "error")
        return redirect(url_for('primeira_analise'))

    username_val = get_username_from_link(
        username_from_input) if "github.com" in username_from_input or "gitlab.com" in username_from_input else username_from_input

    if not username_val:
        flash("Forneça um nome de usuário ou URL de perfil válido.", "error")
        return redirect(url_for('primeira_analise'))

    # Determina a plataforma a partir da URL se fornecida, senão usa a do formulário
    if "gitlab.com" in username_from_input:
        platform = 'gitlab'
    elif "github.com" in username_from_input:
        platform = 'github'
    else:
        platform = platform_from_form

    profile_url_val = f"https://{platform}.com/{username_val}"

    # --- 2. Lógica de Análise Principal ---
    try:
        logger.info(f"Iniciando análise para: Plataforma: {platform}, Usuário: {username_val}")

        # --- Busca inicial de repositórios ---
        if platform == 'gitlab':
            repositories_api_data = gitlab_collector.get_gitlab_repositories(username_val)
        else:
            repositories_api_data = github_collector.get_github_repositories(username_val)

        if isinstance(repositories_api_data, dict) and "error" in repositories_api_data:
            flash(f"Erro ao buscar repositórios: {repositories_api_data['details']}", "error")
            return redirect(url_for('primeira_analise'))

        if not repositories_api_data:
            flash(f"Nenhum repositório público encontrado para '{username_val}' no {platform.capitalize()}.", "warning")
            return redirect(url_for('primeira_analise'))

        # --- Preparação para análise concorrente ---
        evaluated_repos_results = []
        all_unique_languages_set = set()
        user_commit_activity_summary_list = []
        evaluation_tasks_coroutines = []

        MAX_REPOS_TO_ANALYZE = int(os.getenv("MAX_REPOS_TO_ANALYZE", 10))
        repositories_to_analyze = repositories_api_data[:MAX_REPOS_TO_ANALYZE]

        # --- 3. Loop de Coleta de Dados (com direcionamento) ---
        for repo_item in repositories_to_analyze:
            repo_full_name = repo_item.get('full_name')
            if not repo_full_name:
                continue

            # Variáveis para armazenar dados coletados
            readme_content_val, source_code_samples, repo_languages_dict, commit_activity_data = None, {}, {}, {}

            # **DIRECIONAMENTO DA COLETA**
            if repo_item.get('source') == 'gitlab':
                project_id = repo_item.get('id')
                default_branch = repo_item.get('default_branch')
                if project_id and default_branch:
                    user_data = gitlab_collector.get_gitlab_user_data(username_val)
                    user_email = user_data.get('email') if user_data else None

                    readme_content_val = gitlab_collector.get_repo_readme_content(project_id, default_branch)
                    repo_languages_dict = gitlab_collector.get_repo_languages(project_id)
                    main_language = max(repo_languages_dict,
                                        key=repo_languages_dict.get) if repo_languages_dict else None
                    source_code_samples = gitlab_collector.get_repo_source_code_samples(project_id, main_language,
                                                                                        default_branch)
                    commit_activity_data = gitlab_collector.get_user_commit_activity_for_repo(project_id, user_email,
                                                                                              username_val)
            else:  # Padrão para GitHub
                readme_content_val = github_collector.get_repo_readme_content(repo_full_name)
                repo_languages_dict = github_collector.get_repo_languages(repo_full_name)
                main_language = max(repo_languages_dict,
                                    key=repo_languages_dict.get) if repo_languages_dict else repo_item.get('language')
                source_code_samples = github_collector.get_repo_source_code_samples(repo_full_name, main_language)
                commit_activity_data = github_collector.get_user_commit_activity_for_repo(username_val, repo_full_name)

            # Processamento dos dados coletados
            if repo_languages_dict:
                all_unique_languages_set.update(repo_languages_dict.keys())

            if commit_activity_data and not commit_activity_data.get('error'):
                commit_activity_data['repo_name'] = repo_item.get('name')
                user_commit_activity_summary_list.append(commit_activity_data)

            # Preparação dos dados para a IA
            current_repo_eval_details = {
                "name": repo_item.get('name', 'NomeDesconhecido'),
                "description": repo_item.get('description'),
                "readme_content": readme_content_val,
                "html_url": repo_item.get('html_url', '#'),
                "source_code_samples": source_code_samples,
            }

            # **CORREÇÃO DA CHAMADA DA IA**
            evaluation_tasks_coroutines.append(
                gemini_analyzer.evaluate_repository_with_gemini(
                    repo_data=current_repo_eval_details,
                    user_prompt_template_for_gemini=user_gemini_prompt_template_for_repo,
                    commit_activity=commit_activity_data,
                    username=username_val  # Argumento que faltava
                )
            )

        # --- 4. Execução das Análises com a IA ---
        gemini_raw_repo_evaluations = await asyncio.gather(*evaluation_tasks_coroutines, return_exceptions=True)

        for i, raw_eval_result in enumerate(gemini_raw_repo_evaluations):
            repo_context = repositories_to_analyze[i]
            if isinstance(raw_eval_result, Exception):
                logger.error(f"Exceção ao avaliar {repo_context.get('name')}: {raw_eval_result}", exc_info=False)
                score, notes = 0.0, f"Erro na avaliação IA: {str(raw_eval_result)}"
            else:
                score = raw_eval_result.get("score_from_gemini", 0.0)
                notes = raw_eval_result.get("full_gemini_response_text", "Resposta da IA não obtida.")

            evaluated_repos_results.append({
                "repo_name": repo_context.get('name'), "repo_url": repo_context.get('html_url'),
                "score": round(score, 2), "gemini_evaluation_notes": notes,
            })

        # --- 5. Geração da Análise Final e Salvamento ---
        overall_profile_analysis_result = await gemini_analyzer.generate_overall_profile_analysis_with_gemini(
            analyzed_repositories_results=evaluated_repos_results,
            user_commit_activity_summary=user_commit_activity_summary_list,
            candidate_name=candidate_name_from_form,
            profile_username=username_val,
            platform=platform.capitalize()  # Passa a plataforma para a IA
        )
        final_profile_score = overall_profile_analysis_result.get("profile_score", 0.0)
        final_profile_comment = overall_profile_analysis_result.get("overall_comment", "Comentário indisponível.")

        candidate_data_for_db = {
            "nome": candidate_name_from_form, "profile_url": profile_url_val,
            "nota_qualidade": round(final_profile_score, 2),
            "repos_analisados": len(evaluated_repos_results),
            "linguagens": sorted(list(all_unique_languages_set)),
            "comentario_ia": final_profile_comment
        }

        analysis_id = await save_analysis_to_supabase_db(candidate_data_for_db, user_id)

        final_analysis_data = {
            "candidate_name": candidate_name_from_form, "username": username_val,
            "profile_score": final_profile_score, "overall_profile_comment": final_profile_comment,
            "profile_url": profile_url_val, "all_languages_found": sorted(list(all_unique_languages_set)),
            "evaluated_repositories": evaluated_repos_results,
        }

        return render_template('resultado.html', analysis_data=final_analysis_data, analysis_id=analysis_id)

    except Exception as e:
        logger.critical(f"Erro crítico não tratado durante a análise para {username_val}: {e}", exc_info=True)
        flash(f"Ocorreu um erro inesperado durante a análise. Verifique os logs do servidor.", "error")
        return redirect(url_for('primeira_analise'))

@app.route('/historico/candidato/<path:profile_url>')
@login_required
def historico_candidato(profile_url):
    user_id = session['user']['id']
    full_profile_url = f"https://{profile_url}"

    try:
        # Busca todas as análises para uma URL específica do GitHub
        response = supabase_client.table('analises').select("*").eq('user_id', user_id).eq('profile_url',
                                                                                           full_profile_url).order(
            'data_analise', asc=True).execute()

        if not response.data:
            flash("Nenhum histórico encontrado para este candidato.", "warning")
            return redirect(url_for('historico'))

        candidate_name = response.data[0]['nome']

        # Prepara dados para o gráfico de evolução
        chart_labels = [datetime.fromisoformat(item['data_analise']).strftime('%d/%m/%Y') for item in response.data]
        chart_data = [item['nota_qualidade'] for item in response.data]

        # Formata a data para exibição na tabela
        for item in response.data:
            item['data_analise_fmt'] = datetime.fromisoformat(item['data_analise']).strftime('%d/%m/%Y %H:%M')

        return render_template('historico_candidato.html',
                               analyses=response.data,
                               candidate_name=candidate_name,
                               chart_labels=json.dumps(chart_labels),
                               chart_data=json.dumps(chart_data))
    except Exception as e:
        logger.error(f"Erro ao buscar histórico do candidato {profile_url}: {e}", exc_info=True)
        flash("Erro ao carregar o histórico do candidato.", "error")
        return redirect(url_for('historico'))

@app.route('/monitoramento/historico/<int:funcionario_id>')
@login_required
def monitoramento_historico_funcionario(funcionario_id):
    user_id = session['user']['id']
    try:
        funcionario_resp = supabase_client.table('funcionarios').select('nome, profile_url').eq('id', funcionario_id).eq(
            'user_id', user_id).single().execute()

        if not funcionario_resp.data:
            flash("Funcionário não encontrado.", "error")
            return redirect(url_for('monitoramento'))

        funcionario = funcionario_resp.data

        analyses_resp = supabase_client.table('analises').select('*').eq('profile_url', funcionario['profile_url']).eq(
            'user_id', user_id).order('data_analise', desc=True).execute()

        for item in analyses_resp.data:
            item['data_analise_fmt'] = datetime.fromisoformat(item['data_analise']).strftime('%d/%m/%Y %H:%M')

        # Prepara dados para o gráfico de evolução
        chart_labels = [item['data_analise_fmt'] for item in reversed(analyses_resp.data)]
        chart_data = [item['nota_qualidade'] for item in reversed(analyses_resp.data)]

        return render_template(
            'historico_funcionario.html',
            analyses=analyses_resp.data,
            employee_name=funcionario['nome'],
            chart_labels=json.dumps(chart_labels),
            chart_data=json.dumps(chart_data)
        )

    except Exception as e:
        logger.error(f"Erro ao buscar histórico do funcionário {funcionario_id}: {e}", exc_info=True)
        flash("Erro ao carregar o histórico do funcionário.", "error")
        return redirect(url_for('monitoramento'))

@app.route('/resultado/<int:analysis_id>')
@login_required
def resultado(analysis_id):
    user_id = session['user']['id']
    try:
        # Busca a análise específica pelo ID, garantindo que ela pertence ao usuário logado
        response = supabase_client.table('analises').select('*').eq('id', analysis_id).eq('user_id', user_id).single().execute()

        if not response.data:
            flash("Análise não encontrada ou você não tem permissão para vê-la.", "error")
            return redirect(url_for('historico'))

        # Monta o dicionário 'analysis_data' que o template 'resultado.html' espera
        saved_analysis = response.data
        analysis_data = {
            "candidate_name": saved_analysis.get('nome'),
            "github_username": get_username_from_link(saved_analysis.get('profile_url')),
            "profile_score": saved_analysis.get('nota_qualidade'),
            "overall_profile_comment": saved_analysis.get('comentario_ia'),
            "github_profile_url": saved_analysis.get('profile_url'),
            "all_languages_found": saved_analysis.get('linguagens'),
            # Como não salvamos a análise detalhada de cada repositório, esta parte ficará vazia
            "evaluated_repositories": [],
            "message": "Visualizando análise salva."
        }
        return render_template('resultado.html', analysis_data=analysis_data, is_saved_result=True,
                               analysis_id=analysis_id)

    except Exception as e:
        logger.error(f"Erro ao buscar análise salva {analysis_id}: {e}", exc_info=True)
        flash("Ocorreu um erro ao tentar visualizar a análise salva.", "error")
        return redirect(url_for('historico'))


@app.route('/resultado/<int:analysis_id>/download')
@login_required
def download_pdf(analysis_id):
    user_id = session['user']['id']
    try:
        # 1. Busca os dados da análise (lógica existente)
        response = supabase_client.table('analises').select('*').eq('id', analysis_id).eq('user_id',
                                                                                          user_id).single().execute()

        if not response.data:
            flash("Análise não encontrada para gerar o PDF.", "error")
            return redirect(url_for('historico'))

        analysis_data = response.data
        analysis_data['username'] = get_username_from_link(analysis_data.get('profile_url', ''))

        # 2. Lógica para embutir a logo (lógica existente)
        logo_path = os.path.join(app.root_path, 'static', 'logoCorInvertida.png')
        logo_base64 = ""
        try:
            with open(logo_path, "rb") as image_file:
                logo_base64 = base64.b64encode(image_file.read()).decode('utf-8')
        except FileNotFoundError:
            logger.warning(f"Arquivo de logo não encontrado em: {logo_path}")

        # 3. Renderiza o template HTML (lógica existente)
        html_para_pdf = render_template('relatorio_pdf.html',
                                        analysis_data=analysis_data,
                                        data_emissao=datetime.now().strftime('%d/%m/%Y'),
                                        logo_base64=logo_base64)

        # ==================== INÍCIO DA CORREÇÃO ====================

        # 4. Define uma função de callback para encontrar arquivos locais (fontes, imagens)
        def link_callback(uri, rel):
            """
            Converte URIs de arquivos (ex: fonts/Roboto.ttf) para caminhos absolutos no sistema.
            """
            # Remove o '/static/' se houver e junta com o caminho base da pasta static
            static_dir = os.path.join(app.root_path, 'static')
            relative_path = uri.lstrip('/static/').lstrip('/')
            file_path = os.path.join(static_dir, relative_path)

            if os.path.isfile(file_path):
                return file_path
            return uri  # Retorna a URI original se o arquivo não for encontrado

        # 5. Converte o HTML para PDF usando a nova biblioteca e o callback
        result_file = BytesIO()
        pisa_status = pisa.CreatePDF(
            BytesIO(html_para_pdf.encode("UTF-8")),
            dest=result_file,
            encoding='UTF-8',
            link_callback=link_callback  # <-- Adiciona o callback aqui
        )

        if pisa_status.err:
            logger.error(f"Erro na geração do PDF com pisa: {pisa_status.err}")
            raise Exception("Erro ao converter HTML para PDF.")

        # ===================== FIM DA CORREÇÃO ======================

        # 6. Prepara o nome do arquivo e a resposta (lógica existente)
        nome_candidato = analysis_data.get('nome', 'candidato').replace(' ', '_')
        nome_arquivo = f"Analise_{nome_candidato}_{datetime.now().strftime('%Y-%m-%d')}.pdf"

        return Response(
            result_file.getvalue(),
            mimetype="application/pdf",
            headers={"Content-Disposition": f"attachment;filename={nome_arquivo}"}
        )

    except Exception as e:
        logger.error(f"Erro ao gerar PDF para análise {analysis_id}: {e}", exc_info=True)
        flash("Ocorreu um erro ao gerar o relatório em PDF.", "error")
        return redirect(url_for('resultado', analysis_id=analysis_id))
@app.route('/avaliacao')
@login_required
def avaliacao_tecnica_page():
    return render_template('avaliacao_tecnica.html')


# Rota para processar o envio do formulário e exibir o resultado
@app.route('/avaliacao', methods=['POST'])
@login_required
def avaliacao_tecnica_submit():
    repo_url = request.form.get('repo_url')
    proposta_desafio = request.form.get('proposta_desafio')
    prompt_template = request.form.get('correction_prompt_template')

    if not repo_url or not proposta_desafio or not prompt_template:
        flash("Todos os campos são obrigatórios.", "error")
        return redirect(url_for('avaliacao_tecnica_page'))

    repo_full_name = get_repo_full_name_from_url(repo_url)
    if not repo_full_name:
        flash("A URL do repositório parece ser inválida.", "error")
        return redirect(url_for('avaliacao_tecnica_page'))

    try:
        logger.info(f"Iniciando Avaliação Técnica para o repositório: {repo_full_name}")

        # 1. Coleta os dados do repositório (reutilizando nossas funções)
        readme = get_repo_readme_content(repo_full_name)
        languages = get_repo_languages(repo_full_name)
        main_language = max(languages, key=languages.get) if languages else None
        code_samples = get_repo_source_code_samples(repo_full_name, main_language, max_files=5)

        repo_data_for_eval = {
            "name": repo_full_name,
            "readme_content": readme,
            "source_code_samples": code_samples
        }

        # 2. Constrói o prompt final com os dados do formulário e do repo
        dados_repo_texto = f"README: {readme}\nAmostras de Código: {json.dumps(code_samples, indent=2)}"
        final_prompt = prompt_template.format(
            proposta_do_desafio=proposta_desafio,
            dados_do_repositorio=dados_repo_texto
        )

        # 3. Roda a avaliação do Gemini com o novo prompt
        evaluation_result = asyncio.run(evaluate_repository_with_gemini(repo_data_for_eval, final_prompt, None))

        # 4. Monta o dicionário para exibir na página de resultado
        analysis_data = {
            "candidate_name": f"Avaliação de: {repo_full_name}",
            "github_profile_url": repo_url,
            "profile_score": evaluation_result.get('score_from_gemini', 0),
            "overall_profile_comment": evaluation_result.get('full_gemini_response_text',
                                                             "Não foi possível gerar a avaliação."),
            "all_languages_found": list(languages.keys()) if languages else [],
            "evaluated_repositories": []  # Sem sub-lista, pois é uma análise única
        }

        return render_template('resultado.html', analysis_data=analysis_data)

    except Exception as e:
        logger.critical(f"Erro crítico ao avaliar repositório {repo_full_name}: {e}", exc_info=True)
        flash(f"Ocorreu um erro inesperado durante a avaliação: {str(e)}", "error")
        return redirect(url_for('avaliacao_tecnica_page'))


def get_repo_full_name_from_url(url):
    match = re.search(r"github\.com/([^/]+/[^/]+)", url)
    return match.group(1).replace('.git', '') if match else None


@app.route('/avaliacoes', methods=['GET', 'POST'])
@login_required
def lista_desafios():
    user_id = session['user']['id']

    if request.method == 'POST':
        titulo = request.form.get('titulo')
        proposta = request.form.get('proposta')
        if titulo and proposta:
            supabase_client.table('desafios').insert({
                'titulo': titulo,
                'proposta': proposta,
                'user_id': user_id
            }).execute()
            flash("Novo desafio de avaliação criado com sucesso!", "success")
        return redirect(url_for('lista_desafios'))

    # GET: Busca e exibe todos os desafios do usuário
    response = supabase_client.table('desafios').select('*').eq('user_id', user_id).order('created_at',
                                                                                          desc=True).execute()
    desafios = response.data if response.data else []
    return render_template('avaliacoes_lista.html', desafios=desafios)


@app.route('/avaliacoes/<int:desafio_id>', methods=['GET', 'POST'])
@login_required
def detalhe_desafio(desafio_id):
    user_id = session['user']['id']
    if request.method == 'POST':
        try:
            # A rota agora simplesmente CHAMA a tarefa de processamento
            asyncio.run(processar_avaliacao_tecnica_task(desafio_id, user_id, request.form))
            flash("Análise do candidato concluída e salva com sucesso!", "success")
        except Exception as e:
            logger.error(f"Erro ao processar submissão: {e}", exc_info=True)
            flash(f"Ocorreu um erro durante a avaliação: {str(e)}", "error")

        return redirect(url_for('detalhe_desafio', desafio_id=desafio_id))

    # Lógica GET para exibir a página (sem alterações)
    desafio_resp = supabase_client.table('desafios').select('*').eq('id', desafio_id).eq('user_id',
                                                                                         user_id).single().execute()
    if not desafio_resp.data:
        flash("Desafio não encontrado.", "error");
        return redirect(url_for('lista_desafios'))

    submissoes_resp = supabase_client.table('submissoes').select('*, analises!inner(nota_qualidade)').eq(
        'desafio_id', desafio_id).order('created_at', desc=True).execute()


    return render_template('desafio_detalhe.html', desafio=desafio_resp.data, submissoes=submissoes_resp.data or [])

# ===================================================================
# --- ROTAS DE EXCLUSÃO ---
# ===================================================================

def delete_item_from_db(supabase_client, table_name, item_id, user_id, match_user=True):
    """
    Função auxiliar que executa a exclusão de um item em qualquer tabela.
    """
    try:
        query = supabase_client.table(table_name).delete()
        match_condition = {'id': item_id}
        if match_user:
            match_condition['user_id'] = user_id

        response = query.match(match_condition).execute()
        return bool(response.data)
    except Exception as e:
        app.logger.error(f"Erro ao excluir item {item_id} da tabela {table_name}: {e}")
        return False

@app.route('/delete_analysis/<int:analysis_id>', methods=['POST'])
@login_required
def delete_analysis(analysis_id):
    user_id = session['user']['id']
    if delete_item_from_db(supabase_client, 'analises', analysis_id, user_id):
        flash('Análise excluída com sucesso!', 'success')
    else:
        flash('Não foi possível excluir a análise.', 'danger')
    return redirect(url_for('historico'))


@app.route('/delete_employee/<int:employee_id>', methods=['POST'])
@login_required
def delete_employee(employee_id):
    user_id = session['user']['id']
    # Adicionar lógica para apagar registros dependentes se necessário
    if delete_item_from_db(supabase_client, 'funcionarios', employee_id, user_id):
        flash('Funcionário excluído com sucesso!', 'success')
    else:
        flash('Não foi possível excluir o funcionário.', 'danger')
    return redirect(url_for('monitoramento'))

@app.route('/delete_challenge/<int:challenge_id>', methods=['POST'])
@login_required
def delete_challenge(challenge_id):
    user_id = session['user']['id']

    if delete_item_from_db(supabase_client, 'desafios', challenge_id, user_id):
        flash('Desafio de avaliação excluído com sucesso!', 'success')
    else:
        flash('Não foi possível excluir o desafio.', 'danger')
    return redirect(url_for('lista_desafios'))


@app.route('/delete_submission/<int:submission_id>', methods=['POST'])
@login_required
def delete_submission(submission_id):
    user_id = session['user']['id']

    submission_resp = supabase_client.table('submissoes').select('desafio_id').eq('id', submission_id).eq('user_id',
                                                                                                          user_id).single().execute()

    if not submission_resp.data:
        flash('Submissão não encontrada.', 'danger')
        return redirect(url_for('lista_desafios'))

    desafio_id = submission_resp.data['desafio_id']

    if delete_item_from_db(supabase_client, 'submissoes', submission_id, user_id):
        flash('Submissão excluída com sucesso!', 'success')
    else:
        flash('Não foi possível excluir a submissão.', 'danger')

    return redirect(url_for('detalhe_desafio', desafio_id=desafio_id))


if __name__ == '__main__':
    port = int(os.environ.get("FLASK_RUN_PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "1") == "1" or os.environ.get("FLASK_ENV") == "development"
    logger.info(f"Iniciando servidor Flask em modo {'debug' if debug_mode else 'produção'} na porta {port}.")
    app.run(debug=debug_mode, port=port, host="0.0.0.0")