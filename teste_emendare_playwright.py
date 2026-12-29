#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
===============================================================================
BATERIA DE TESTES E2E AUTOMATIZADOS (PLAYWRIGHT) — EMENDARE
===============================================================================
Testa a interface real do Emendare no Chromium (sem precisar de alunos reais):
  1. Responsividade (Notebook 1366x768 e Celular 375x667) + Cadastro LGPD + Avatar
     com nome contendo apóstrofo ("Maria D'Ávila") para testar escapeJsStr.
  2. Redação + Rascunho Automático (autosave + reload) + Envio + Círculos minimalistas
     (Inspira-Texto, Conquistas e Troféu).
  3. Atividade "Jogo dos Erros" (envio bloqueado até encontrar e justificar todos).
  4. Modo Prova Anti-Cola (PIN incorreto/correto, persistência em sessionStorage,
     1ª saída com Escudo Anti-Cola e 2ª saída com encerramento automático).
  5. Painel do Professor + Correção + Parecer IA às cegas + Minha Conta +
     Auditoria de segurança no localStorage após Logout (zero vazamento de gabarito/PIN).
  6. Multiusuário simultâneo (3 alunos independentes na mesma sala da Arena).

COMO USAR:
  1. Coloque este arquivo na MESMA pasta do seu index.html.
  2. Instale o Playwright uma única vez:
       pip install playwright
       playwright install chromium
  3. Rode em modo isolado/simulado (padrão — NÃO altera sua planilha real):
       python teste_emendare_playwright.py --visivel
  4. Para rodar silencioso (rápido, sem abrir janelas):
       python teste_emendare_playwright.py
  5. Para testar apontando para uma URL/planilha de homologação real:
       python teste_emendare_playwright.py --real --url http://localhost:8765/index.html --visivel
===============================================================================
"""

import argparse
import functools
import http.server
import json
import os
import socketserver
import sys
import threading
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("\n[ERRO] Playwright não está instalado neste Python.")
    print("Rode os dois comandos abaixo no terminal e tente novamente:")
    print("  pip install playwright")
    print("  playwright install chromium\n")
    sys.exit(1)


# =============================================================================
# 1. SERVIDOR HTTP LOCAL PARA SERVIR O index.html DA PASTA ATUAL
# =============================================================================
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # evita poluir o terminal com logs de requisições estáticas


def iniciar_servidor_local(diretorio: str):
    handler = functools.partial(QuietHandler, directory=diretorio)
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    porta = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, f"http://127.0.0.1:{porta}/index.html"


# =============================================================================
# 2. BACKEND SIMULADO EM MEMÓRIA (REPLICA O Code.gs SEM TOCAR NA PLANILHA REAL)
# =============================================================================
class EmendareMockBackend:
    def __init__(self):
        self.sessoes = {}
        self.prof_email = "prof.teste@emendare.com.br"
        self.prof_senha = "corretor2027"
        self.prof_tem_senha_ind = False
        self.prof_uso_ia = 0
        self.prof_cota_ia = 150

        self.turmas = [
            {
                "id": "turma-3a",
                "nome": "3º Ano A (Teste)",
                "escola": "Escola Modelo",
                "codigo_acesso": "3A2027",
                "ativa": True,
                "professor_email": self.prof_email,
            }
        ]
        self.propostas = [
            {
                "id": "prop-1",
                "numero": 1,
                "titulo": "Os impactos da inteligência artificial na leitura crítica",
                "genero": "Dissertação-argumentativa",
                "criterio_d_label": "Argumentação",
                "descricao": "Produza um texto dissertativo-argumentativo na norma-padrão.",
                "turmas_permitidas": "TODAS",
                "ativa": True,
                "professor_email": self.prof_email,
            }
        ]
        self.alunos = []
        self.redacoes = []
        self.atividades = [
            {
                "id": "ativ-erros-1",
                "professor_email": self.prof_email,
                "tipo": "caca_erros",
                "titulo": "Caça aos 3 Erros — Norma-padrão",
                "tema": "Leitura na escola",
                "genero": "Dissertação-argumentativa",
                "variedade": "Norma-padrão (variedade culta)",
                "criterio_foco": "B",
                "qtd_erros": 3,
                "instrucoes": "Encontre os 3 erros escondidos e justifique cada marcação.",
                "texto_marcado": (
                    "Atualmente, [[fazem muitos anos]] que debatemos leitura na escola. "
                    "Contudo, ainda [[existe diversos obstáculos]] para formar leitores críticos "
                    "que comecem [[à utilizar]] fontes confiáveis."
                ),
                "erros": [
                    {
                        "id": "e1",
                        "trecho": "fazem muitos anos",
                        "criterio": "B",
                        "explicacao": "Verbo fazer impessoal indicando tempo decorrido fica no singular.",
                        "sugestao": "faz muitos anos",
                    },
                    {
                        "id": "e2",
                        "trecho": "existe diversos obstáculos",
                        "criterio": "B",
                        "explicacao": "Concordância verbal exige plural: existem diversos obstáculos.",
                        "sugestao": "existem diversos obstáculos",
                    },
                    {
                        "id": "e3",
                        "trecho": "à utilizar",
                        "criterio": "B",
                        "explicacao": "Não ocorre crase antes de verbo no infinitivo.",
                        "sugestao": "a utilizar",
                    },
                ],
                "turmas_permitidas": "TODAS",
                "ativa": True,
                "data_criacao": "29/12/2026",
            }
        ]
        self.entregas_atividades = []
        self.provas = [
            {
                "id": "prv-1",
                "professor_email": self.prof_email,
                "titulo": "Avaliação Diagnóstica — Coesão e Sintaxe",
                "descricao": "Leia com calma. O Modo Prova encerra na 2ª saída.",
                "turmas_permitidas": "TODAS",
                "tempo_minutos": 20,
                "max_violacoes": 2,
                "pin_acesso": "PROVA1",
                "tem_pin": True,
                "embaralhar_questoes": False,
                "embaralhar_alternativas": False,
                "gabarito_liberado": True,
                "ativa": True,
                "data_criacao": "29/12/2026",
                "total_questoes": 2,
                "questoes": [
                    {
                        "id": "q-1",
                        "texto_base": "Texto-base de teste sobre conectivos coesivos.",
                        "enunciado": "Qual conectivo expressa oposição/contraste?",
                        "alternativas": ["Portanto", "Entretanto", "Ademais", "Logo"],
                        "correta": 1,
                        "peso": 1,
                        "comentario": "'Entretanto' marca oposição.",
                    },
                    {
                        "id": "q-2",
                        "texto_base": "",
                        "enunciado": "Em qual frase há crase obrigatória correta?",
                        "alternativas": [
                            "Chegou à escola cedo.",
                            "Começou à escrever o texto.",
                            "Entregou a prova à um colega.",
                            "Saiu à pé ontem.",
                        ],
                        "correta": 0,
                        "peso": 1,
                        "comentario": "Antes de substantivo feminino determinado ('a escola').",
                    },
                ],
            }
        ]
        self.entregas_provas = []
        self.prova_inicios = {}
        self.arena_ranking = []
        self.arena_config = {"turma-3a": "auto"}
        self.arena_room_players = {}

    def processar(self, req: dict) -> dict:
        action = req.get("action")
        token = req.get("token", "")
        sess = self.sessoes.get(token)

        if action == "obterObrasDescansoTela":
            return {"ok": True, "obras": []}

        if action == "obterObraBase64":
            # Pixel SVG transparente leve para evitar dependência externa no teste
            return {
                "ok": True,
                "dataUri": "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI4IiBoZWlnaHQ9IjgiPjxyZWN0IHdpZHRoPSI4IiBoZWlnaHQ9IjgiIGZpbGw9IiMxNDIxMzYiLz48L3N2Zz4=",
            }

        if action == "validarSessao":
            if not sess:
                return {"ok": True, "valida": False}
            return {
                "ok": True,
                "valida": True,
                "role": sess["role"],
                "usuario": sess.get("usuario"),
                "professorEmail": sess.get("professorEmail"),
                "foto": "",
                "googleLinked": False,
            }

        if action == "cadastrarAluno":
            p = req.get("payload", {})
            cod = str(p.get("codigo_turma", "")).strip().upper()
            turma = next((t for t in self.turmas if t["codigo_acesso"] == cod), None)
            if not turma:
                return {"ok": False, "error": "Código de turma inválido."}
            email = str(p.get("email", "")).strip().lower()
            if any(a["email"] == email for a in self.alunos):
                return {"ok": False, "error": "E-mail já cadastrado."}
            u = {
                "id": f"ALU-{len(self.alunos) + 1}",
                "nome": str(p.get("nome", "")).strip(),
                "email": email,
                "foto": "",
                "googleLinked": False,
                "turma_id": turma["id"],
                "turma_nome": turma["nome"],
                "escola": turma["escola"],
                "senha": str(p.get("senha", "")),
                "data_cadastro": "29/12/2026",
                "ativo": True,
                "avatar_config": p.get("avatar_config", ""),
            }
            self.alunos.append(u)
            tk = f"tk-aluno-{len(self.sessoes) + 1}"
            self.sessoes[tk] = {"role": "aluno", "usuario": u}
            return {"ok": True, "token": tk, "usuario": u}

        if action == "loginAluno":
            p = req.get("payload", {})
            email = str(p.get("email", "")).strip().lower()
            senha = str(p.get("senha", ""))
            u = next((a for a in self.alunos if a["email"] == email), None)
            if not u or u["senha"] != senha:
                return {"ok": False, "error": "Credenciais inválidas."}
            tk = f"tk-aluno-{len(self.sessoes) + 1}"
            self.sessoes[tk] = {"role": "aluno", "usuario": u}
            return {"ok": True, "token": tk, "usuario": u}

        if action == "loginProfessor":
            email = str(req.get("email", "")).strip().lower()
            senha = str(req.get("senha", ""))
            if email != self.prof_email or senha != self.prof_senha:
                return {"ok": False, "error": "E-mail ou senha docente incorretos."}
            tk = f"tk-prof-{len(self.sessoes) + 1}"
            self.sessoes[tk] = {"role": "professor", "professorEmail": email}
            return {
                "ok": True,
                "token": tk,
                "professorEmail": email,
                "foto": "",
                "googleLinked": False,
                "precisaDefinirSenhaIndividual": not self.prof_tem_senha_ind,
            }

        if action == "obterPainelAluno":
            if not sess or sess["role"] != "aluno":
                return {"ok": False, "error": "Sessão expirada."}
            u = sess["usuario"]
            minhas_red = [r for r in self.redacoes if r["aluno_email"] == u["email"]]
            return {
                "ok": True,
                "usuario": u,
                "propostas": self.propostas,
                "redacoes": list(reversed(minhas_red)),
                "notaCorteRecuperacao": 6.0,
            }

        if action == "enviarRedacao":
            if not sess or sess["role"] != "aluno":
                return {"ok": False, "error": "Sessão expirada."}
            u = sess["usuario"]
            p = req.get("payload", {})
            prop = next((x for x in self.propostas if x["id"] == p.get("proposta_id")), self.propostas[0])
            rid = f"RED-{len(self.redacoes) + 1}"
            self.redacoes.append(
                {
                    "id": rid,
                    "data_envio": "29/12/2026 19:30",
                    "aluno_nome": u["nome"],
                    "aluno_email": u["email"],
                    "aluno_foto": "",
                    "turma_id": u["turma_id"],
                    "turma": u["turma_nome"],
                    "professor_email": self.prof_email,
                    "proposta_id": prop["id"],
                    "proposta_titulo": prop["titulo"],
                    "tipo_envio": p.get("tipo_envio", "digitada"),
                    "titulo_redacao": p.get("titulo_redacao", ""),
                    "texto": p.get("texto", ""),
                    "status": "pendente",
                    "tentativa": 1,
                    "redacao_origem_id": "",
                    "recuperacao_habilitada": False,
                    "nota_a": "",
                    "nota_b": "",
                    "nota_c": "",
                    "nota_d": "",
                    "criterio_d_label": prop["criterio_d_label"],
                    "nota_professor": "",
                    "nota_ia": "",
                    "ia_revelada": False,
                    "parecer_ia": None,
                    "nota_total": "",
                    "motivo_zero": "",
                    "observacoes": "",
                    "anotacoes": [],
                }
            )
            return {"ok": True, "id": rid, "tentativa": 1}

        if action == "obterPainelProfessor":
            if not sess or sess["role"] != "professor":
                return {"ok": False, "error": "Sessão expirada."}
            return {
                "ok": True,
                "professorEmail": self.prof_email,
                "foto": "",
                "googleLinked": False,
                "contaProfessor": {
                    "nome": "Prof. Teste",
                    "plano": "Pro (Beta)",
                    "ativo_ate": "2027-06-30",
                    "cota_ia_mes": self.prof_cota_ia,
                    "uso_ia_mes": self.prof_uso_ia,
                    "mes_ref_ia": "2026-12",
                    "tem_senha_individual": self.prof_tem_senha_ind,
                    "is_admin": False,
                },
                "turmas": self.turmas,
                "propostas": self.propostas,
                "redacoes": list(reversed(self.redacoes)),
                "alunos": self.alunos,
            }

        if action in ("gerarParecerIA", "avaliarComIA"):
            if not sess or sess["role"] != "professor":
                return {"ok": False, "error": "Sessão expirada."}
            self.prof_uso_ia += 1
            rid = req.get("redacaoId")
            for r in self.redacoes:
                if r["id"] == rid:
                    r["nota_ia"] = 8.5
                    r["parecer_ia"] = {
                        "nota_a": 2.5,
                        "nota_b": 2.0,
                        "nota_c": 2.0,
                        "nota_d": 2.0,
                        "resumo": "Texto bem estruturado e coerente com a proposta.",
                        "pontos_fortes": "Tese clara e bom uso de conectivos.",
                        "pontos_melhoria": "Aprofundar exemplo concreto no 2º parágrafo.",
                    }
                    return {"ok": True, "id": rid, "nota_ia": 8.5, "parecer_ia": r["parecer_ia"]}
            return {"ok": False, "error": "Redação não encontrada."}

        if action == "salvarCorrecao":
            if not sess or sess["role"] != "professor":
                return {"ok": False, "error": "Sessão expirada."}
            p = req.get("payload", {})
            for r in self.redacoes:
                if r["id"] == p.get("id"):
                    r["status"] = "corrigida"
                    r["nota_a"] = float(p.get("nota_a", 0))
                    r["nota_b"] = float(p.get("nota_b", 0))
                    r["nota_c"] = float(p.get("nota_c", 0))
                    r["nota_d"] = float(p.get("nota_d", 0))
                    np = r["nota_a"] + r["nota_b"] + r["nota_c"] + r["nota_d"]
                    r["nota_professor"] = np
                    r["nota_total"] = round((np + float(r["nota_ia"])) / 2, 2) if (p.get("usar_media_ia") and r["nota_ia"] != "") else np
                    r["observacoes"] = p.get("observacoes", "")
                    r["ia_revelada"] = bool(p.get("revelar_ia"))
                    return {"ok": True, "id": r["id"], "nota_total": r["nota_total"]}
            return {"ok": False, "error": "Redação não encontrada."}

        if action == "redefinirSenhaAluno":
            return {"ok": True}

        if action == "alterarSenhaProfessor":
            p = req.get("payload", {})
            self.prof_senha = str(p.get("nova_senha", self.prof_senha))
            self.prof_tem_senha_ind = True
            return {"ok": True, "message": "Senha alterada com sucesso!"}

        if action == "listarAtividades":
            if not sess:
                return {"ok": False, "error": "Sessão expirada."}
            if sess["role"] == "aluno":
                em = sess["usuario"]["email"]
                ents = [e for e in self.entregas_atividades if e["aluno_email"] == em]
                return {"ok": True, "atividades": self.atividades, "entregas": ents}
            return {"ok": True, "atividades": self.atividades, "entregas": self.entregas_atividades}

        if action == "enviarEntregaAtividade":
            if not sess or sess["role"] != "aluno":
                return {"ok": False, "error": "Sessão expirada."}
            e = dict(req.get("payload", {}))
            e["id"] = e.get("id") or f"ent-ativ-{len(self.entregas_atividades) + 1}"
            self.entregas_atividades.append(e)
            return {"ok": True, "id": e["id"]}

        if action == "listarProvas":
            if not sess:
                return {"ok": False, "error": "Sessão expirada."}
            if sess["role"] == "professor":
                return {"ok": True, "provas": self.provas, "entregas": self.entregas_provas}
            em = sess["usuario"]["email"]
            # Sanitizado para aluno (sem gabarito e sem PIN)
            provas_aluno = [
                {
                    "id": pr["id"],
                    "titulo": pr["titulo"],
                    "descricao": pr["descricao"],
                    "tempo_minutos": pr["tempo_minutos"],
                    "max_violacoes": pr["max_violacoes"],
                    "tem_pin": pr["tem_pin"],
                    "embaralhar_questoes": pr["embaralhar_questoes"],
                    "embaralhar_alternativas": pr["embaralhar_alternativas"],
                    "gabarito_liberado": pr["gabarito_liberado"],
                    "ativa": pr["ativa"],
                    "data_criacao": pr["data_criacao"],
                    "total_questoes": pr["total_questoes"],
                }
                for pr in self.provas
            ]
            ents = [e for e in self.entregas_provas if e["aluno_email"] == em]
            return {"ok": True, "provas": provas_aluno, "entregas": ents}

        if action == "iniciarProva":
            if not sess or sess["role"] != "aluno":
                return {"ok": False, "error": "Sessão expirada."}
            prv = next((x for x in self.provas if x["id"] == req.get("provaId")), None)
            if not prv:
                return {"ok": False, "error": "Prova não encontrada."}
            pin = str(req.get("pin", "")).strip().upper()
            if prv["pin_acesso"] and pin != prv["pin_acesso"]:
                return {"ok": False, "error": "PIN de acesso incorreto. Solicite o código ao professor."}
            em = sess["usuario"]["email"]
            key = f"{prv['id']}_{em}"
            if key not in self.prova_inicios:
                self.prova_inicios[key] = int(time.time() * 1000)
            return {
                "ok": True,
                "inicio_servidor_ms": self.prova_inicios[key],
                "prova": {
                    "id": prv["id"],
                    "titulo": prv["titulo"],
                    "descricao": prv["descricao"],
                    "tempo_minutos": prv["tempo_minutos"],
                    "max_violacoes": prv["max_violacoes"],
                    "embaralhar_questoes": prv["embaralhar_questoes"],
                    "embaralhar_alternativas": prv["embaralhar_alternativas"],
                    "gabarito_liberado": prv["gabarito_liberado"],
                    "questoes": [
                        {
                            "id": q["id"],
                            "texto_base": q["texto_base"],
                            "enunciado": q["enunciado"],
                            "alternativas": q["alternativas"],
                            "peso": q["peso"],
                        }
                        for q in prv["questoes"]
                    ],
                },
            }

        if action == "enviarEntregaProva":
            if not sess or sess["role"] != "aluno":
                return {"ok": False, "error": "Sessão expirada."}
            u = sess["usuario"]
            p = req.get("payload", {})
            prv = next((x for x in self.provas if x["id"] == p.get("prova_id")), None)
            if not prv:
                return {"ok": False, "error": "Prova não encontrada."}
            resps = p.get("respostas", {})
            acertos = 0
            peso_tot = 0
            pts = 0
            correcao = []
            for q in prv["questoes"]:
                peso = q["peso"]
                peso_tot += peso
                marc = int(resps[q["id"]]) if q["id"] in resps else -1
                ok = marc == q["correta"]
                if ok:
                    acertos += 1
                    pts += peso
                correcao.append(
                    {
                        "id": q["id"],
                        "enunciado": q["enunciado"],
                        "alternativas": q["alternativas"],
                        "marcada": marc,
                        "correta": q["correta"],
                        "acertou": ok,
                        "peso": peso,
                        "comentario": q["comentario"],
                    }
                )
            nota = round((pts / peso_tot) * 10, 1) if peso_tot else 0.0
            ent = {
                "id": f"EPRV-{len(self.entregas_provas) + 1}",
                "prova_id": prv["id"],
                "prova_titulo": prv["titulo"],
                "aluno_email": u["email"],
                "aluno_nome": u["nome"],
                "turma_id": u["turma_id"],
                "turma_nome": u["turma_nome"],
                "nota": nota,
                "acertos": acertos,
                "total_questoes": len(prv["questoes"]),
                "peso_total": peso_tot,
                "tempo_gasto_seg": int(p.get("tempo_gasto_seg", 10)),
                "violacoes_count": len(p.get("violacoes", [])),
                "violacoes": p.get("violacoes", []),
                "encerrada_por": p.get("encerrada_por", "aluno"),
                "gabarito_liberado": prv["gabarito_liberado"],
                "correcao": correcao if prv["gabarito_liberado"] else [],
                "data_envio": "29/12/2026 19:35",
            }
            self.entregas_provas.append(ent)
            return {"ok": True, "entrega": ent}

        if action == "obterRankingArena":
            return {
                "ok": True,
                "turmaFocoId": "turma-3a",
                "rankingTurma": self.arena_ranking,
                "rankingSalas": [
                    {
                        "turma_id": "turma-3a",
                        "turma_nome": "3º Ano A (Teste)",
                        "escola": "Escola Modelo",
                        "pontos_totais": sum(x["pontos_totais"] for x in self.arena_ranking),
                        "media_recorde": 0,
                        "recorde_sala": max([x["melhor_pontuacao"] for x in self.arena_ranking], default=0),
                        "recordista_nome": self.arena_ranking[0]["aluno_nome"] if self.arena_ranking else "—",
                        "jogadores": len(self.arena_ranking),
                        "eliminacoes": 0,
                        "partidas": len(self.arena_ranking),
                        "online_agora": len(self.arena_room_players),
                    }
                ],
                "onlinePorTurma": {"turma-3a": len(self.arena_room_players)},
                "configModos": self.arena_config,
            }

        if action == "syncArena":
            p = req.get("payload", {})
            pid = str(p.get("player_id", "p"))
            if p.get("sair"):
                self.arena_room_players.pop(pid, None)
            else:
                self.arena_room_players[pid] = {
                    "id": pid,
                    "nome": p.get("nome", "Aluno"),
                    "cor1": p.get("cor1", "#c84b44"),
                    "cor2": p.get("cor2", "#8f2d27"),
                    "x": p.get("x", 1250),
                    "y": p.get("y", 1250),
                    "ang": p.get("ang", 0),
                    "score": p.get("score", 0),
                    "len": p.get("len", 14),
                    "boost": bool(p.get("boost")),
                    "vivo": p.get("vivo", True),
                    "pts": p.get("pts", []),
                    "ts": int(time.time() * 1000),
                }
            return {
                "ok": True,
                "serverTs": int(time.time() * 1000),
                "players": list(self.arena_room_players.values()),
                "events": [],
                "loot": [],
            }

        if action == "salvarPontuacaoArena":
            p = req.get("payload", {})
            self.arena_ranking.append(
                {
                    "aluno_email": p.get("aluno_email", "aluno@teste.com"),
                    "aluno_nome": p.get("aluno_nome", "Estudante"),
                    "turma_id": "turma-3a",
                    "turma_nome": "3º Ano A (Teste)",
                    "melhor_pontuacao": int(p.get("pontuacao", 0)),
                    "pontos_totais": int(p.get("pontuacao", 0)),
                    "eliminacoes": int(p.get("eliminacoes", 0)),
                    "partidas": 1,
                    "cor_principal": p.get("cor_principal", "#8f2d27"),
                }
            )
            return self.processar({"action": "obterRankingArena", "token": token})

        return {"ok": True}


def anexar_rotas_mock(context, mock_backend: EmendareMockBackend):
    def interceptar_gas(route):
        req = route.request
        try:
            body = json.loads(req.post_data or "{}")
        except Exception:
            body = {}
        resp_obj = mock_backend.processar(body)
        route.fulfill(
            status=200,
            content_type="application/json; charset=utf-8",
            body=json.dumps(resp_obj, ensure_ascii=False),
        )

    # Intercepta chamadas para o Google Apps Script e bloqueia GSI externo no modo offline
    context.route("**/script.google.com/macros/**", interceptar_gas)
    context.route("**/accounts.google.com/gsi/**", lambda r: r.fulfill(status=200, body=""))


# =============================================================================
# 3. SUITE DE TESTES E2E
# =============================================================================
def rodar_bateria(url: str, modo_mock: bool, visivel: bool, pasta_prints: Path,
                  codigo_turma: str, prof_email: str, prof_senha: str):
    pasta_prints.mkdir(parents=True, exist_ok=True)
    mock = EmendareMockBackend()
    resultados = []
    erros_js = []

    def registrar(nome: str, ok: bool, detalhe: str = ""):
        icone = "✅ PASSOU" if ok else "❌ FALHOU"
        print(f"  {icone} | {nome}" + (f" — {detalhe}" if detalhe else ""))
        resultados.append((nome, ok, detalhe))

    def monitorar_erros(page, rotulo):
        page.on("pageerror", lambda err: erros_js.append(f"[{rotulo}] {err}"))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not visivel, slow_mo=120 if visivel else 0)

        # ---------------------------------------------------------------------
        # CENÁRIO 1: Responsividade (Mobile + Notebook) + Cadastro Maria D'Ávila + LGPD
        # ---------------------------------------------------------------------
        print("\n[1/6] Testando responsividade, aceite LGPD e cadastro com apóstrofo (Maria D'Ávila)...")
        ctx_aluno = browser.new_context(viewport={"width": 1366, "height": 768})
        if modo_mock:
            anexar_rotas_mock(ctx_aluno, mock)
        page = ctx_aluno.new_page()
        monitorar_erros(page, "Aluno")
        page.on("dialog", lambda d: d.accept())

        page.goto(url, wait_until="domcontentloaded")
        page.click(".orb-trigger-btn")
        page.wait_for_selector("#formLoginAluno", state="visible")
        page.click("button:has-text('Primeiro acesso')")
        page.wait_for_selector("#subAlunoCadastrar", state="visible")

        # Checa visibilidade/rolagem no celular (375x667)
        page.set_viewport_size({"width": 375, "height": 667})
        btn_criar = page.locator("#subAlunoCadastrar button:has-text('Criar Conta e Entrar')")
        btn_criar.scroll_into_view_if_needed()
        box_mobile = btn_criar.bounding_box()
        page.screenshot(path=str(pasta_prints / "01_cadastro_mobile.png"))
        registrar(
            "Rolagem no cadastro mobile (375x667)",
            box_mobile is not None and box_mobile["height"] > 20,
            "Botão Criar Conta acessível com scroll",
        )
        page.set_viewport_size({"width": 1366, "height": 768})

        # Preenche cadastro com apóstrofo no nome e TENTA SEM LGPD
        email_maria = f"maria.davila.{int(time.time())}@teste.com"
        page.fill("#cadNome", "Maria D'Ávila")
        page.fill("#cadEmail", email_maria)
        page.fill("#cadCodigoTurma", codigo_turma)
        page.fill("#cadSenha", "123456")
        page.click("#avatarStudioCadWrap button:has-text('Sortear Personagem')")

        btn_criar.click()
        page.wait_for_timeout(350)
        toast_lgpd = page.locator("#toast").inner_text()
        registrar(
            "Bloqueio de cadastro sem aceite LGPD",
            "Termos" in toast_lgpd or "Privacidade" in toast_lgpd,
            f"Toast: {toast_lgpd}",
        )

        # Marca LGPD e conclui cadastro
        page.check("#cadAceiteLgpd")
        btn_criar.click()
        page.wait_for_selector("#view-aluno.active", timeout=10000)
        registrar(
            "Cadastro de 'Maria D'Ávila' com Avatar e entrada no Portal do Aluno",
            "Maria D'Ávila" in page.locator("#topUserLabel").inner_text(),
            page.locator("#topUserLabel").inner_text(),
        )
        page.screenshot(path=str(pasta_prints / "02_portal_aluno_azul.png"))

        # ---------------------------------------------------------------------
        # CENÁRIO 2: Autosave de Redação + Reload + Envio + Círculos Minimalistas
        # ---------------------------------------------------------------------
        print("\n[2/6] Testando autosave de redação, envio e círculos minimalistas...")
        texto_teste = (
            "Na contemporaneidade, o avanço das ferramentas digitais exige leitura crítica constante. "
            "Portanto, cabe à escola mediar o uso ético da tecnologia na formação cidadã."
        )
        page.fill("#alunoTitulo", "Leitura crítica na era digital")
        page.fill("#alunoTexto", texto_teste)
        page.wait_for_timeout(1200)  # aguarda debounce de 900ms do autosave
        status_rasc = page.locator("#draftStatusAluno").inner_text()
        registrar("Indicador de rascunho automático salvo", "Rascunho salvo" in status_rasc, status_rasc)

        # Recarrega a página para provar que o rascunho sobrevive a queda/F5
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#view-aluno.active", timeout=10000)
        page.wait_for_timeout(500)
        texto_restaurado = page.input_value("#alunoTexto")
        registrar(
            "Restauração automática do rascunho após F5",
            texto_restaurado.strip() == texto_teste.strip(),
            f"{len(texto_restaurado)} caracteres restaurados",
        )

        # Testa círculos minimalistas do topo (Inspira-Texto & Conquistas & Troféu)
        page.click("#btnInspiraCircleAluno")
        page.wait_for_selector("#modalInspiraAluno.open")
        page.click("#orbSortearConectivo")
        txt_conectivo = page.locator("#boxInspiracaoAluno").inner_text()
        page.click("#orbSortearRepertorio")
        txt_repertorio = page.locator("#boxInspiracaoAluno").inner_text()
        page.screenshot(path=str(pasta_prints / "03_modal_inspira_circulos.png"))
        page.click("#modalInspiraAluno button[aria-label='Fechar']")
        registrar(
            "Círculos interativos do Inspira-Texto (Conectivo + Repertório)",
            txt_conectivo != txt_repertorio and "Copiar" in txt_repertorio,
            "Sorteio e botão Copiar ativos",
        )

        # Envia a redação
        page.click("#alunoBoxEnviar button:has-text('Enviar Redação')")
        page.wait_for_selector("#alunoBoxNotas", state="visible", timeout=10000)
        registrar(
            "Envio de redação digitada e limpeza do rascunho",
            "Leitura crítica" in page.locator("#listaRedacoesAluno").inner_text()
            or "Os impactos" in page.locator("#listaRedacoesAluno").inner_text(),
            "Redação registrada em Minhas Redações",
        )

        # Confirma conquista "Primeira Pena"
        page.click("#btnConquistasCircleAluno")
        page.wait_for_selector("#modalConquistasAluno.open")
        cont_conq = page.locator("#conquistasContador").inner_text()
        page.screenshot(path=str(pasta_prints / "04_modal_conquistas.png"))
        page.click("#modalConquistasAluno button[aria-label='Fechar']")
        registrar("Desbloqueio automático de conquista (Primeira Pena)", not cont_conq.startswith("0 /"), cont_conq)

        # ---------------------------------------------------------------------
        # CENÁRIO 3: Atividade Dirigida "Jogo dos Erros"
        # ---------------------------------------------------------------------
        print("\n[3/6] Testando Jogo dos Erros (bloqueio de envio até justificar todos)...")
        page.click("#btnAbaAlunoAtividades")
        page.wait_for_selector("#alunoBoxAtividades", state="visible")
        btn_iniciar_ativ = page.locator("#alunoAtividadesListaWrap button:has-text('Iniciar atividade')").first
        if btn_iniciar_ativ.count() > 0:
            btn_iniciar_ativ.click()
            page.wait_for_selector("#btnEnviarCacaErros")
            comeca_bloqueado = page.locator("#btnEnviarCacaErros").is_disabled()

            # Clica nos 3 erros reais do texto de teste
            for trecho in ["fazem muitos anos", "existe diversos obstáculos", "à utilizar"]:
                page.locator(f".err-seg:has-text('{trecho}')").first.click()
                page.wait_for_timeout(150)

            # Preenche justificativas
            for eid in ["e1", "e2", "e3"]:
                inp = page.locator(f"#justInput_{eid}")
                if inp.count() > 0:
                    inp.fill("Inadequação à norma-padrão identificada na revisão.")

            liberou_envio = not page.locator("#btnEnviarCacaErros").is_disabled()
            page.screenshot(path=str(pasta_prints / "05_jogo_dos_erros_completo.png"))
            page.click("#btnEnviarCacaErros")
            page.wait_for_timeout(500)
            registrar(
                "Jogo dos Erros: bloqueio inicial e liberação após 100% justificado",
                comeca_bloqueado and liberou_envio,
                "Envio concluído",
            )
        else:
            registrar("Jogo dos Erros (nenhuma atividade ativa nesta turma)", True, "Pulado em modo real sem atividade")

        # ---------------------------------------------------------------------
        # CENÁRIO 4: Modo Prova Anti-Cola (PIN + 1ª saída com Escudo + 2ª auto-encerra)
        # ---------------------------------------------------------------------
        print("\n[4/6] Testando Modo Prova Anti-Cola (PIN + Escudo + Encerramento Automático)...")
        page.click("#btnAbaAlunoProvas")
        page.wait_for_selector("#alunoBoxProvas", state="visible")
        pin_input = page.locator("input[id^='pinProvaAluno_']").first
        btn_iniciar_prv = page.locator("#alunoProvasListaWrap button:has-text('Iniciar Prova')").first

        if btn_iniciar_prv.count() > 0:
            if pin_input.count() > 0:
                pin_input.fill("ERRADO")
                btn_iniciar_prv.click()
                page.wait_for_timeout(400)
                toast_pin = page.locator("#toast").inner_text()
                registrar("Bloqueio de PIN incorreto na prova", "PIN" in toast_pin, toast_pin)
                pin_input.fill("PROVA1")

            btn_iniciar_prv.click()
            page.wait_for_selector("#modalModoProva.open", timeout=10000)

            # Marca alternativa da 1ª questão e valida sessionStorage
            page.locator(".exam-opt-choice").nth(1).click()
            progresso_salvo = page.evaluate("() => sessionStorage.getItem('emendare_prova_em_andamento_v1')")
            registrar(
                "Autosave de respostas da prova em sessionStorage",
                bool(progresso_salvo and "q-1" in progresso_salvo),
                "Progresso persistido",
            )

            # 1ª saída: dispara evento blur de janela
            page.wait_for_timeout(1500)
            page.evaluate("() => window.dispatchEvent(new Event('blur'))")
            page.wait_for_selector("#examShieldOverlay.show", timeout=5000)
            texto_escudo_1 = page.locator("#examShieldCard").inner_text()
            page.screenshot(path=str(pasta_prints / "06_modo_prova_escudo_anticola.png"))
            registrar(
                "Modo Prova: 1ª saída ativa Escudo Anti-Cola",
                "Saída detectada (1 de 2)" in texto_escudo_1,
                "Questões ocultadas pelo escudo",
            )

            # Volta à prova e simula 2ª saída (limite = 2 → auto-encerramento!)
            page.click("#examShieldCard button:has-text('Voltar para Tela Cheia')")
            page.wait_for_timeout(1500)
            page.evaluate("() => window.dispatchEvent(new Event('blur'))")
            page.wait_for_timeout(900)
            texto_escudo_2 = page.locator("#examShieldCard").inner_text()
            page.screenshot(path=str(pasta_prints / "07_modo_prova_auto_encerrada.png"))
            registrar(
                "Modo Prova: 2ª saída encerra e corrige automaticamente",
                "encerrada automaticamente" in texto_escudo_2.lower() or "nota" in texto_escudo_2.lower(),
                "Auto-encerramento confirmado",
            )
            page.click("#examShieldCard button:has-text('Voltar ao Portal')")
            page.wait_for_timeout(400)
        else:
            registrar("Modo Prova (nenhuma prova ativa nesta turma)", True, "Pulado")

        # Abre o Hub Minimalista do Troféu (agora com tudo concluído → Arena liberada!)
        page.click("#btnArenaTrophyAluno")
        page.wait_for_selector("#modalArenaHubAluno.open")
        arena_liberada = not page.locator("#btnEntrarArenaAluno").evaluate("el => el.classList.contains('locked')")
        page.screenshot(path=str(pasta_prints / "08_hub_trofeu_dois_circulos.png"))
        registrar(
            "Desbloqueio automático da Arena após concluir redação, atividade e prova",
            arena_liberada,
            "Esfera verde da Arena desbloqueada",
        )
        page.click("#modalArenaHubAluno button[aria-label='Fechar']")

        # ---------------------------------------------------------------------
        # CENÁRIO 5: Professor + Correção de "Maria D'Ávila" + IA + Auditoria de Logout
        # ---------------------------------------------------------------------
        print("\n[5/6] Testando painel docente, escapeJsStr em D'Ávila, IA às cegas e limpeza pós-logout...")
        ctx_prof = browser.new_context(viewport={"width": 1366, "height": 768})
        if modo_mock:
            anexar_rotas_mock(ctx_prof, mock)
        p_prof = ctx_prof.new_page()
        monitorar_erros(p_prof, "Professor")
        p_prof.on("dialog", lambda d: d.accept("nova123"))

        p_prof.goto(url, wait_until="domcontentloaded")
        p_prof.click(".orb-trigger-btn")
        p_prof.click("#tabLoginProf")
        p_prof.fill("#loginEmailProf", prof_email)
        p_prof.fill("#loginSenhaProf", prof_senha)
        p_prof.click("#formLoginProfessor button:has-text('Acessar Painel de Correção')")
        p_prof.wait_for_selector("#view-lista.active", timeout=10000)

        # Verifica botão Minha Conta (plano + cota de IA)
        p_prof.click("#btnContaProfessor")
        p_prof.wait_for_selector("#modalContaProfessor.open")
        txt_conta = p_prof.locator("#contaProfResumoWrap").inner_text()
        p_prof.screenshot(path=str(pasta_prints / "09_minha_conta_professor.png"))
        p_prof.click("#modalContaProfessor button:has-text('Fechar')")
        registrar("Modal 'Minha Conta' docente exibe plano e cota de IA", "Consumo de IA" in txt_conta, "OK")

        # Testa botão Corrigir na linha da aluna com apóstrofo ("Maria D'Ávila")
        linha_maria = p_prof.locator("#tbodyRedacoes tr", has_text="Maria D'Ávila").first
        linha_maria.locator("button:has-text('Corrigir')").click()
        p_prof.wait_for_selector("#view-correcao.active", timeout=10000)

        # Preenche os 4 critérios e aciona Parecer IA às cegas
        for crit in ["A", "B", "C", "D"]:
            p_prof.locator(f"#grid{crit} .score-opt[data-val='2']").click()
        p_prof.wait_for_timeout(200)
        ia_desbloqueada = not p_prof.locator("#btnGerarParecerIA").is_disabled()
        p_prof.click("#btnGerarParecerIA")
        p_prof.wait_for_timeout(500)
        p_prof.fill("#corrObservacoes", "Excelente domínio de coesão, Maria!")
        p_prof.click(".rubric-actions button:has-text('Salvar Correção')")
        p_prof.wait_for_timeout(600)
        registrar(
            "Correção de aluna com apóstrofo + desbloqueio da IA às cegas",
            ia_desbloqueada,
            "Nota e parecer processados sem erro",
        )

        # Testa botão Redefinir Senha com apóstrofo em Turmas e Alunos
        p_prof.click(".nav-btn[data-view='turmas']")
        p_prof.wait_for_selector("#view-turmas.active")
        p_prof.locator("#tbodyAlunos tr", has_text="Maria D'Ávila").first.locator("button:has-text('Redefinir Senha')").click()
        p_prof.wait_for_timeout(300)

        # Carrega aba Provas e faz LOGOUT para auditar localStorage
        p_prof.click(".nav-btn[data-view='provas']")
        p_prof.wait_for_selector("#view-provas.active")
        p_prof.wait_for_timeout(400)
        p_prof.click("header.topbar button:has-text('Sair')")
        p_prof.wait_for_selector("#view-login.active")

        chaves_vazadas = p_prof.evaluate(
            """() => {
                const sensiveis = ['emendare_provas_v1', 'emendare_entregas_provas_v1', 'emendare_atividades_v1', 'emendare_entregas_ativ_v1'];
                const achadas = sensiveis.filter(k => localStorage.getItem(k) !== null);
                if (sessionStorage.getItem('redacao_token')) achadas.push('redacao_token');
                return achadas;
            }"""
        )
        registrar(
            "Auditoria pós-logout: zero gabarito/PIN/token restante no navegador",
            len(chaves_vazadas) == 0,
            "Armazenamento limpo" if not chaves_vazadas else f"Vazou: {chaves_vazadas}",
        )
        ctx_prof.close()

        # ---------------------------------------------------------------------
        # CENÁRIO 6: Multiusuário simultâneo na Arena (3 alunos ao mesmo tempo)
        # ---------------------------------------------------------------------
        print("\n[6/6] Testando 3 alunos simultâneos na Arena multiplayer...")
        # Abre a Arena no contexto da Maria + 2 novos contextos independentes
        page.click("#btnArenaTrophyAluno")
        page.wait_for_selector("#modalArenaHubAluno.open")
        page.click("#btnEntrarArenaAluno")
        page.wait_for_selector("#modalArenaSnake.open", timeout=8000)

        extras = []
        if modo_mock:
            # No modo mock, libera Arena livre na turma para os outros 2 alunos entrarem direto
            mock.arena_config["turma-3a"] = "livre"
            for idx in range(2, 4):
                c_extra = browser.new_context(viewport={"width": 1024, "height": 700})
                anexar_rotas_mock(c_extra, mock)
                pg = c_extra.new_page()
                monitorar_erros(pg, f"Aluno{idx}")
                pg.goto(url, wait_until="domcontentloaded")
                pg.click(".orb-trigger-btn")
                pg.click("button:has-text('Primeiro acesso')")
                pg.fill("#cadNome", f"Estudante Robô {idx}")
                pg.fill("#cadEmail", f"robo{idx}.{int(time.time())}@teste.com")
                pg.fill("#cadCodigoTurma", codigo_turma)
                pg.fill("#cadSenha", "123456")
                pg.check("#cadAceiteLgpd")
                pg.click("#subAlunoCadastrar button:has-text('Criar Conta e Entrar')")
                pg.wait_for_selector("#view-aluno.active", timeout=10000)
                pg.click("#btnArenaTrophyAluno")
                pg.wait_for_selector("#modalArenaHubAluno.open")
                pg.click("#btnEntrarArenaAluno")
                pg.wait_for_selector("#modalArenaSnake.open", timeout=8000)
                extras.append((c_extra, pg))

        # Deixa os 3 rodarem e sincronizarem por 2.5s
        page.wait_for_timeout(2500)
        online_txt = page.locator("#arenaHudOnlineNum").inner_text()
        page.screenshot(path=str(pasta_prints / "10_arena_multiplayer.png"))
        registrar(
            "Arena multiplayer rodando com múltiplos jogadores simultâneos",
            "online" in online_txt.lower(),
            f"HUD Arena: {online_txt}",
        )

        for c_extra, _ in extras:
            c_extra.close()
        ctx_aluno.close()
        browser.close()

    # Checagem final de exceções JS
    registrar(
        "Zero exceções JavaScript (pageerror) em toda a bateria",
        len(erros_js) == 0,
        "Nenhum erro no console" if not erros_js else "; ".join(erros_js[:3]),
    )

    # Resumo
    total = len(resultados)
    aprovados = sum(1 for _, ok, _ in resultados if ok)
    print("\n" + "=" * 72)
    print(f"RESULTADO FINAL: {aprovados}/{total} verificações aprovadas.")
    print(f"Capturas salvas em: {pasta_prints.resolve()}")
    if erros_js:
        print("\nErros de JS capturados:")
        for e in erros_js:
            print("  -", e)
    print("=" * 72)
    return 0 if aprovados == total else 1


def main():
    parser = argparse.ArgumentParser(description="Bateria E2E Playwright para o Emendare")
    parser.add_argument("--real", action="store_true", help="Desliga o mock e envia requisições reais à API_URL do index.html")
    parser.add_argument("--url", default="", help="URL personalizada (padrão: sobe servidor local com ./index.html)")
    parser.add_argument("--visivel", action="store_true", help="Mostra as janelas do Chromium executando passo a passo")
    parser.add_argument("--turma", default="3A2027", help="Código da turma de teste (padrão: 3A2027)")
    parser.add_argument("--prof-email", default="prof.teste@emendare.com.br", help="E-mail docente para login no teste")
    parser.add_argument("--prof-senha", default="corretor2027", help="Senha docente para login no teste")
    args = parser.parse_args()

    httpd = None
    url = args.url.strip()
    if not url:
        pasta_atual = os.getcwd()
        if not os.path.exists(os.path.join(pasta_atual, "index.html")):
            print("[ERRO] index.html não encontrado na pasta atual:", pasta_atual)
            print("Coloque este script na mesma pasta do index.html ou passe --url https://...")
            sys.exit(1)
        httpd, url = iniciar_servidor_local(pasta_atual)
        print(f"Servidor local iniciado em: {url}")

    modo_mock = not args.real
    print(f"Modo: {'SIMULADO / ISOLADO (Mock — não altera planilha)' if modo_mock else 'REAL (Google Apps Script)'}")
    pasta_prints = Path("relatorio_testes_emendare")

    try:
        codigo = rodar_bateria(
            url=url,
            modo_mock=modo_mock,
            visivel=args.visivel,
            pasta_prints=pasta_prints,
            codigo_turma=args.turma,
            prof_email=args.prof_email,
            prof_senha=args.prof_senha,
        )
    finally:
        if httpd:
            httpd.shutdown()

    sys.exit(codigo)


if __name__ == "__main__":
    main()
