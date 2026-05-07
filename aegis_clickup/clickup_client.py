import os
import requests
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("CLICKUP_TOKEN")
USER_ID = os.getenv("CLICKUP_USER_ID")
TEAM_ID = os.getenv("CLICKUP_TEAM_ID")

HEADERS = {
    "Authorization": TOKEN,
    "Content-Type": "application/json"
}

BASE_URL = "https://api.clickup.com/api/v2"
MENTION_SCAN_PAGES = int(os.getenv("CLICKUP_MENTION_SCAN_PAGES", "1"))


def _validar_config():
    if not TOKEN:
        raise RuntimeError("Variável CLICKUP_TOKEN não encontrada no .env.")
    if not USER_ID:
        raise RuntimeError("Variável CLICKUP_USER_ID não encontrada no .env.")


def _obter_team_id():
    if TEAM_ID:
        return TEAM_ID

    res = requests.get(f"{BASE_URL}/team", headers=HEADERS, timeout=30)
    res.raise_for_status()

    teams = res.json().get("teams", [])
    if not teams:
        raise RuntimeError("Nenhum workspace do ClickUp foi encontrado para este token.")

    return teams[0]["id"]


def _listar_tarefas_atribuidas(team_id):
    url = f"{BASE_URL}/team/{team_id}/task"

    params = {
        "assignees[]": USER_ID,
        "include_closed": "false",
        "subtasks": "true",
        "order_by": "updated",
        "reverse": "true",
    }

    res = requests.get(url, headers=HEADERS, params=params, timeout=30)
    res.raise_for_status()
    return res.json()


def _listar_tarefas_recentes(team_id, pages=1):
    tarefas = []
    url = f"{BASE_URL}/team/{team_id}/task"

    for page in range(max(pages, 1)):
        params = {
            "include_closed": "false",
            "subtasks": "true",
            "order_by": "updated",
            "reverse": "true",
            "page": page,
        }
        res = requests.get(url, headers=HEADERS, params=params, timeout=30)
        res.raise_for_status()
        payload = res.json()
        tarefas.extend(payload.get("tasks", []))

        if payload.get("last_page", True):
            break

    return tarefas


def _comentarios_tarefa(task_id):
    res = requests.get(f"{BASE_URL}/task/{task_id}/comment", headers=HEADERS, timeout=30)
    res.raise_for_status()
    return res.json().get("comments", [])


def _tem_mencao_ao_usuario(comments):
    user_id = int(USER_ID)

    for comment in comments:
        for bloco in comment.get("comment", []):
            if bloco.get("type") == "tag":
                tagged_user = bloco.get("user", {})
                if tagged_user.get("id") == user_id:
                    return True

    return False


def atualizar_status(task_id, novo_status):
    url = f"{BASE_URL}/task/{task_id}"
    res = requests.put(url, headers=HEADERS, json={"status": novo_status}, timeout=30)
    res.raise_for_status()
    return res.json()


def adicionar_comentario(task_id, texto):
    url = f"{BASE_URL}/task/{task_id}/comment"
    res = requests.post(url, headers=HEADERS, json={"comment_text": texto}, timeout=30)
    res.raise_for_status()
    return res.json()


def obter_detalhes_tarefa(task_id):
    task_res = requests.get(f"{BASE_URL}/task/{task_id}", headers=HEADERS, timeout=30)
    task_res.raise_for_status()
    task = task_res.json()

    descricao = task.get("text_content") or task.get("description") or ""

    comments = _comentarios_tarefa(task_id)
    ultimos = [
        {
            "autor": c.get("user", {}).get("username", ""),
            "texto": c.get("comment_text", ""),
            "data": c.get("date", ""),
        }
        for c in comments[-5:]
        if c.get("comment_text", "").strip()
    ]

    return {"descricao": descricao, "comentarios": ultimos}


def listar_anotacoes_hoje():
    from utils import obter_seller

    _validar_config()
    team_id = _obter_team_id()

    hoje_inicio = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    hoje_ms = int(hoje_inicio.timestamp() * 1000)

    atribuidas = _listar_tarefas_atribuidas(team_id)

    tarefas_de_hoje = [
        t for t in atribuidas.get("tasks", [])
        if int(t.get("date_updated", 0) or 0) >= hoje_ms
    ][:20]

    anotacoes = []
    for task in tarefas_de_hoje:
        comments = _comentarios_tarefa(task["id"])
        novos = [
            {
                "autor": c.get("user", {}).get("username", ""),
                "texto": c.get("comment_text", ""),
                "data": c.get("date", "0"),
            }
            for c in comments
            if int(c.get("date", 0) or 0) >= hoje_ms and c.get("comment_text", "").strip()
        ]
        if novos:
            anotacoes.append({
                "task_id": task["id"],
                "nome": task.get("name", ""),
                "seller": obter_seller(task),
                "url": task.get("url", ""),
                "comentarios": sorted(novos, key=lambda x: int(x["data"] or 0), reverse=True),
            })

    return sorted(anotacoes, key=lambda x: int(x["comentarios"][0]["data"] or 0), reverse=True)


def listar_minhas_tarefas():
    _validar_config()
    team_id = _obter_team_id()
    atribuida_payload = _listar_tarefas_atribuidas(team_id)
    tarefas_por_id = {}

    for task in atribuida_payload.get("tasks", []):
        task["_origem"] = "atribuida"
        tarefas_por_id[task["id"]] = task

    tarefas_recentes = _listar_tarefas_recentes(team_id, pages=MENTION_SCAN_PAGES)

    for task in tarefas_recentes:
        if task["id"] in tarefas_por_id:
            continue

        comments = _comentarios_tarefa(task["id"])
        if _tem_mencao_ao_usuario(comments):
            task["_origem"] = "mencao"
            tarefas_por_id[task["id"]] = task

    return {"tasks": list(tarefas_por_id.values())}
