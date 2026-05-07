from clickup_client import listar_minhas_tarefas, atualizar_status, adicionar_comentario
from ai_agent import analisar_tarefas
from utils import formatar_data, obter_seller
from datetime import datetime


STATUS_EM_ABERTO = {"aberto", "em processo", "acompanhamento", "to do", "open", "in progress"}

_tarefas_sessao = []


def _filtrar_tarefas_abertas(tarefas):
    abertas = []
    for tarefa in tarefas.get("tasks", []):
        status = tarefa.get("status", {}).get("status", "").strip().lower()
        if status in STATUS_EM_ABERTO:
            abertas.append(tarefa)
    return abertas


def _ordenar_tarefas(tarefas):
    def chave(tarefa):
        due_date = tarefa.get("due_date")
        due_sort = int(due_date) if due_date else 9999999999999
        prioridade = (tarefa.get("priority") or {}).get("orderindex")
        prioridade_sort = int(prioridade) if prioridade else 999
        return (due_sort, prioridade_sort, tarefa.get("name", ""))
    return sorted(tarefas, key=chave)


def _agrupar_por_seller_e_origem(tarefas):
    grupos = {}
    for tarefa in tarefas:
        seller = obter_seller(tarefa)
        origem = tarefa.get("_origem", "desconhecida")
        grupos.setdefault(seller, {}).setdefault(origem, []).append(tarefa)
    return grupos


def _prazo_alerta(timestamp_ms):
    if not timestamp_ms:
        return ""
    agora = datetime.now().timestamp() * 1000
    diff_dias = (int(timestamp_ms) - agora) / (1000 * 60 * 60 * 24)
    if diff_dias < 0:
        return f"  ⚠️  VENCIDA há {abs(int(diff_dias))} dia(s)"
    if diff_dias <= 1:
        return "  🔴 vence HOJE"
    if diff_dias <= 3:
        return f"  🟡 vence em {int(diff_dias)} dia(s)"
    return ""


def _imprimir_tarefas_organizadas(tarefas):
    global _tarefas_sessao
    _tarefas_sessao = _ordenar_tarefas(tarefas)
    grupos = _agrupar_por_seller_e_origem(_tarefas_sessao)

    if not grupos:
        print("Nenhuma tarefa em aberto encontrada.")
        return

    indice = 1
    mapa = {}

    for seller in sorted(grupos):
        print(f"\nSELLER: {seller}")

        for origem in sorted(grupos[seller]):
            print(f"  Origem: {origem}")

            for tarefa in grupos[seller][origem]:
                status = tarefa.get("status", {}).get("status", "sem status")
                prioridade = (tarefa.get("priority") or {}).get("priority", "não definida")
                prazo = formatar_data(tarefa.get("due_date"))
                alerta = _prazo_alerta(tarefa.get("due_date"))
                link = tarefa.get("url", "sem link")
                print(
                    f"  [{indice}] {tarefa.get('name', 'sem nome')} | "
                    f"status: {status} | prioridade: {prioridade} | prazo: {prazo}{alerta} | {link}"
                )
                mapa[indice] = tarefa
                indice += 1

    _tarefas_sessao = mapa


def planejar_dia():
    tarefas = listar_minhas_tarefas()
    tarefas_abertas = _filtrar_tarefas_abertas(tarefas)

    print("\n📋 TAREFAS EM ABERTO:")
    _imprimir_tarefas_organizadas(tarefas_abertas)

    print("\n🧠 AEGIS ANALISANDO...\n")

    try:
        analise = analisar_tarefas({"tasks": tarefas_abertas})
    except RuntimeError as exc:
        print(f"Erro: {exc}")
        return

    print(analise)


def _obter_tarefa_por_numero(numero_str):
    try:
        numero = int(numero_str)
    except ValueError:
        print("Número inválido.")
        return None

    tarefa = _tarefas_sessao.get(numero)
    if not tarefa:
        print(f"Tarefa [{numero}] não encontrada. Use /planejar_dia para carregar a lista.")
    return tarefa


def cmd_status(args):
    if not args:
        print("Uso: /status <número>")
        return

    tarefa = _obter_tarefa_por_numero(args[0])
    if not tarefa:
        return

    status_atual = tarefa.get("status", {}).get("status", "sem status")
    print(f'\nTarefa: {tarefa.get("name")}')
    print(f"Status atual: {status_atual}")
    novo = input("Novo status: ").strip()

    if not novo:
        print("Cancelado.")
        return

    try:
        atualizar_status(tarefa["id"], novo)
        tarefa["status"]["status"] = novo
        print(f'✅ Status atualizado para "{novo}".')
    except Exception as exc:
        print(f"Erro ao atualizar status: {exc}")


def cmd_comentar(args):
    if not args:
        print("Uso: /comentar <número>")
        return

    tarefa = _obter_tarefa_por_numero(args[0])
    if not tarefa:
        return

    print(f'\nTarefa: {tarefa.get("name")}')
    texto = input("Comentário: ").strip()

    if not texto:
        print("Cancelado.")
        return

    try:
        adicionar_comentario(tarefa["id"], texto)
        print("✅ Comentário enviado.")
    except Exception as exc:
        print(f"Erro ao enviar comentário: {exc}")


AJUDA = """
Comandos disponíveis:
  /planejar_dia         Carrega e analisa suas tarefas abertas
  /status <n>           Atualiza o status da tarefa de número [n]
  /comentar <n>         Adiciona um comentário na tarefa de número [n]
  sair                  Encerra o programa
"""

COMANDOS = {
    "/planejar_dia": lambda _: planejar_dia(),
    "/status": cmd_status,
    "/comentar": cmd_comentar,
    "/ajuda": lambda _: print(AJUDA),
}


if __name__ == "__main__":
    print(AJUDA)

    while True:
        entrada = input("Comando: ").strip()

        if not entrada:
            continue

        if entrada == "sair":
            break

        partes = entrada.split()
        cmd = partes[0]
        args = partes[1:]

        handler = COMANDOS.get(cmd)
        if handler:
            handler(args)
        else:
            print(f'Comando desconhecido: "{cmd}". Digite /ajuda para ver os comandos.')
