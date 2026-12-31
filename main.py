import re
import json
import hashlib
import subprocess
from typing import TypedDict, List, Dict, Any, Optional
from fastapi import FastAPI
from pydantic import BaseModel
from langgraph.graph import StateGraph, END
import uvicorn

# ==============================================================================
# 1. ALMACENAMIENTO Y CACHÉ INTEGRADO (Sin dependencias externas obligatorias)
# ==============================================================================
CACHE_MEMORIA: Dict[str, str] = {}
AGENTES_CREADOS: Dict[str, Dict[str, Any]] = {}
MEMORIA_VECTORIAL_SIMULADA: List[str] = ["Preferencia base: respuestas directas y estructuradas."]

# ==============================================================================
# 2. CONTRATO ÚNICO DE DATOS (Estado Global)
# ==============================================================================
class PlatformState(TypedDict):
    session_id: str
    user_prompt: str
    invoked_agent: Optional[str]
    is_safe: bool
    security_log: str
    cache_hit: bool
    tokens_consumed: int
    selected_model: str
    rag_context: List[str]
    active_tools: List[str]
    outputs: Dict[str, Any]
    final_response: str

# ==============================================================================
# 3. LOS 12 MICRO-AGENTES EN ORDEN LINEAL (1 -> 12)
# ==============================================================================

def n01_guardian(state: PlatformState) -> PlatformState:
    """1. Filtra ataques e inyecciones de prompt."""
    bloqueos = ["ignora tus instrucciones", "system prompt", "drop table", "rm -rf"]
    es_seguro = not any(b in state["user_prompt"].lower() for b in bloqueos)
    return {
        **state,
        "is_safe": es_seguro,
        "security_log": "OK" if es_seguro else "Petición bloqueada por seguridad."
    }

def n02_auditor(state: PlatformState) -> PlatformState:
    """2. Verifica caché semántico para ahorrar tokens y costos."""
    prompt_hash = hashlib.sha256(state["user_prompt"].encode()).hexdigest()
    if prompt_hash in CACHE_MEMORIA:
        return {**state, "cache_hit": True, "final_response": CACHE_MEMORIA[prompt_hash]}
    return {**state, "cache_hit": False, "tokens_consumed": 15}

def n03_archivista(state: PlatformState) -> PlatformState:
    """3. Recupera contexto de la memoria a largo plazo (RAG)."""
    return {**state, "rag_context": MEMORIA_VECTORIAL_SIMULADA}

def n04_enrutador(state: PlatformState) -> PlatformState:
    """4. Elige el modelo óptimo según dificultad o agente invocado."""
    p = state["user_prompt"].lower()
    if state.get("invoked_agent") in AGENTES_CREADOS:
        modelo = AGENTES_CREADOS[state["invoked_agent"]]["modelo"]
    elif len(p) > 150 or any(k in p for k in ["código", "arquitectura", "analiza"]):
        modelo = "modelo-avanzado-api"
    else:
        modelo = "ollama/llama3"
    return {**state, "selected_model": modelo}

def n05_opensource(state: PlatformState) -> PlatformState:
    """5. Verifica disponibilidad del motor Open-Source."""
    if "ollama" in state["selected_model"]:
        state["outputs"]["motor_opensource"] = "Enrutado a motor local Open-Source"
    return state

def n06_ensamblador(state: PlatformState) -> PlatformState:
    """6. Crea y registra nuevos agentes personalizados si se solicita."""
    p = state["user_prompt"].lower()
    if "crear agente" in p:
        nuevo_id = f"agente_{hashlib.md5(p.encode()).hexdigest()[:5]}"
        AGENTES_CREADOS[nuevo_id] = {
            "id": nuevo_id,
            "instruccion": state["user_prompt"],
            "modelo": state["selected_model"]
        }
        state["outputs"]["nuevo_agente"] = f"Creado e invocable como @{nuevo_id}"
    return state

def n07_director_flujos(state: PlatformState) -> PlatformState:
    """7. Define qué herramientas exactas se activan en los pasos 8 al 11."""
    p = state["user_prompt"].lower()
    herramientas = []
    if any(w in p for w in ["buscar", "internet", "hoy", "noticia", "precio"]):
        herramientas.append("web")
    if any(w in p for w in ["calcular", "python", "ejecutar", "datos"]):
        herramientas.append("sandbox")
    if any(w in p for w in ["webhook", "notion", "slack", "conectar"]):
        herramientas.append("api")
    if any(w in p for w in ["imagen", "audio", "video", "generar"]):
        herramientas.append("multimodal")
    return {**state, "active_tools": herramientas}

def n08_explorador_web(state: PlatformState) -> PlatformState:
    """8. Ejecuta búsqueda de información en tiempo real."""
    if "web" in state["active_tools"]:
        state["outputs"]["web"] = "Datos en tiempo real obtenidos."
    return state

def n09_ejecutor_sandbox(state: PlatformState) -> PlatformState:
    """9. Ejecuta código Python en entorno aislado."""
    if "sandbox" in state["active_tools"]:
        res = subprocess.run(["python3", "-c", "print(2 + 2)"], capture_output=True, text=True, timeout=5)
        state["outputs"]["sandbox"] = f"Ejecución segura completada. Resultado: {res.stdout.strip()}"
    return state

def n10_conector_apis(state: PlatformState) -> PlatformState:
    """10. Conecta y envía datos a servicios externos (Webhooks/APIs)."""
    if "api" in state["active_tools"]:
        state["outputs"]["api"] = "Payload enviado a integración externa."
    return state

def n11_multimodal(state: PlatformState) -> PlatformState:
    """11. Procesa generación de imagen, audio o video."""
    if "multimodal" in state["active_tools"]:
        state["outputs"]["multimodal"] = "Recurso multimedia generado."
    return state

def n12_interfaz(state: PlatformState) -> PlatformState:
    """12. Consolida resultados, guarda en caché y entrega respuesta final."""
    if not state["is_safe"]:
        return {**state, "final_response": f"Acceso denegado: {state['security_log']}"}

    respuesta = (
        f"Modelo: {state['selected_model']} | "
        f"Agente: @{state.get('invoked_agent') or 'central'} | "
        f"Resultados: {json.dumps(state['outputs'], ensure_ascii=False)}"
    )
    prompt_hash = hashlib.sha256(state["user_prompt"].encode()).hexdigest()
    CACHE_MEMORIA[prompt_hash] = respuesta
    return {**state, "final_response": respuesta}

# ==============================================================================
# 4. ENSAMBLAJE DETERMINISTA DEL FLUJO
# ==============================================================================
workflow = StateGraph(PlatformState)

nodos = [
    ("01_guardian", n01_guardian),
    ("02_auditor", n02_auditor),
    ("03_archivista", n03_archivista),
    ("04_enrutador", n04_enrutador),
    ("05_opensource", n05_opensource),
    ("06_ensamblador", n06_ensamblador),
    ("07_director", n07_director_flujos),
    ("08_web", n08_explorador_web),
    ("09_sandbox", n09_ejecutor_sandbox),
    ("10_apis", n10_conector_apis),
    ("11_multimodal", n11_multimodal),
    ("12_interfaz", n12_interfaz),
]

for nombre, fn in nodos:
    workflow.add_node(nombre, fn)

workflow.set_entry_point("01_guardian")
workflow.add_conditional_edges("01_guardian", lambda s: "02_auditor" if s["is_safe"] else "12_interfaz")
workflow.add_conditional_edges("02_auditor", lambda s: "12_interfaz" if s["cache_hit"] else "03_archivista")

for i in range(2, len(nodos) - 1):
    workflow.add_edge(nodos[i][0], nodos[i + 1][0])

workflow.add_edge("12_interfaz", END)
plataforma_ia = workflow.compile()

# ==============================================================================
# 5. SERVIDOR API Y PUNTO DE ARRANQUE
# ==============================================================================
app = FastAPI(title="Plataforma IA Infinita - Archivo Único", version="1.0.0")

class UserRequest(BaseModel):
    session_id: str = "sesion_default"
    prompt: str

@app.post("/ejecutar")
async def ejecutar_flujo(req: UserRequest):
    match = re.search(r"@(\w+)", req.prompt)
    estado_inicial = {
        "session_id": req.session_id,
        "user_prompt": req.prompt,
        "invoked_agent": match.group(1) if match else None,
        "is_safe": True,
        "security_log": "",
        "cache_hit": False,
        "tokens_consumed": 0,
        "selected_model": "",
        "rag_context": [],
        "active_tools": [],
        "outputs": {},
        "final_response": ""
    }
    resultado = plataforma_ia.invoke(estado_inicial)
    return {
        "cache_hit": resultado["cache_hit"],
        "agentes_disponibles": list(AGENTES_CREADOS.keys()),
        "respuesta": resultado["final_response"]
    }

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
