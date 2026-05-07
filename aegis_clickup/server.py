from flask import Flask, jsonify, request, render_template
from flask_cors import CORS
from clickup_client import listar_minhas_tarefas, atualizar_status, adicionar_comentario, obter_detalhes_tarefa, listar_anotacoes_hoje
from ai_agent import analisar_tarefas, chat_agent
from utils import formatar_data, obter_seller
from datetime import datetime

app = Flask(__name__)
CORS(app)


@app.get("/")
def index():
    return render_template("index.html")

STATUS_EM_ABERTO = {"aberto", "em processo", "acompanhamento", "to do", "open", "in progress"}


def _enriquecer_tarefa(tarefa):
    due_date = tarefa.get("due_date")
    prazo_fmt = formatar_data(due_date)
    alerta = None

    if due_date:
        agora = datetime.now().timestamp() * 1000
        diff_dias = (int(due_date) - agora) / (1000 * 60 * 60 * 24)
        if diff_dias < 0:
            alerta = {"tipo": "vencida", "texto": f"Vencida há {abs(int(diff_dias))} dia(s)"}
        elif diff_dias <= 1:
            alerta = {"tipo": "hoje", "texto": "Vence hoje"}
        elif diff_dias <= 3:
            alerta = {"tipo": "breve", "texto": f"Vence em {int(diff_dias)} dia(s)"}

    return {
        "id": tarefa.get("id"),
        "nome": tarefa.get("name", "sem nome"),
        "status": tarefa.get("status", {}).get("status", "sem status"),
        "prioridade": (tarefa.get("priority") or {}).get("priority", "não definida"),
        "prazo": prazo_fmt,
        "prazo_alerta": alerta,
        "seller": obter_seller(tarefa),
        "origem": tarefa.get("_origem", "desconhecida"),
        "url": tarefa.get("url", ""),
    }


@app.get("/api/tarefas")
def get_tarefas():
    try:
        payload = listar_minhas_tarefas()
        tarefas = [
            t for t in payload.get("tasks", [])
            if t.get("status", {}).get("status", "").strip().lower() in STATUS_EM_ABERTO
        ]
        return jsonify([_enriquecer_tarefa(t) for t in tarefas])
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500


@app.post("/api/status/<task_id>")
def post_status(task_id):
    data = request.get_json()
    novo = (data or {}).get("status", "").strip()
    if not novo:
        return jsonify({"erro": "Campo 'status' obrigatório."}), 400
    try:
        atualizar_status(task_id, novo)
        return jsonify({"ok": True})
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500


@app.post("/api/comentar/<task_id>")
def post_comentar(task_id):
    data = request.get_json()
    texto = (data or {}).get("texto", "").strip()
    if not texto:
        return jsonify({"erro": "Campo 'texto' obrigatório."}), 400
    try:
        adicionar_comentario(task_id, texto)
        return jsonify({"ok": True})
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500


@app.post("/api/analisar")
def post_analisar():
    data = request.get_json()
    tarefas = data.get("tarefas", [])
    if not tarefas:
        return jsonify({"erro": "Nenhuma tarefa enviada."}), 400

    tarefas_fmt = {"tasks": []}
    for t in tarefas:
        tarefas_fmt["tasks"].append({
            "name": t.get("nome"),
            "status": {"status": t.get("status")},
            "priority": {"priority": t.get("prioridade")},
            "due_date": None,
            "_origem": t.get("origem"),
            "folder": {"name": t.get("seller")},
        })

    try:
        analise = analisar_tarefas(tarefas_fmt)
        return jsonify({"analise": analise})
    except RuntimeError as exc:
        return jsonify({"erro": str(exc)}), 500


@app.get("/api/anotacoes-hoje")
def get_anotacoes_hoje():
    try:
        return jsonify(listar_anotacoes_hoje())
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500


@app.get("/api/tarefa/<task_id>")
def get_tarefa_detalhes(task_id):
    try:
        return jsonify(obter_detalhes_tarefa(task_id))
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500


@app.post("/api/chat")
def post_chat():
    data = request.get_json()
    mensagem = (data or {}).get("mensagem", "").strip()
    historico = (data or {}).get("historico", [])
    tarefas = (data or {}).get("tarefas", [])

    if not mensagem:
        return jsonify({"erro": "Mensagem vazia."}), 400

    try:
        resultado = chat_agent(mensagem, historico, tarefas)
        return jsonify(resultado)
    except RuntimeError as exc:
        return jsonify({"erro": str(exc)}), 500


if __name__ == "__main__":
    print("AEGIS rodando em http://localhost:3001")
    app.run(debug=False, host="127.0.0.1", port=3001)
