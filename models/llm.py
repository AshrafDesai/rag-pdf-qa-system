"""
LLM answer generation using Ollama (local).
"""
import ollama
import os

OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3")


def build_prompt(question, context_chunks):
    """Build a RAG prompt from question and retrieved context."""
    context_parts = []
    for i, chunk in enumerate(context_chunks, 1):
        context_parts.append(f"[Context {i} - Page {chunk['page_num']}]\n{chunk['text']}")

    context_text = "\n\n".join(context_parts)

    prompt = f"""You are a precise document assistant. Answer the question based ONLY on the provided context.
If the answer is not in the context, say "I could not find this information in the provided document."

Context:
{context_text}

Question: {question}

Provide a clear, concise answer. At the end, on a new line write:
CONFIDENCE: <a number from 0 to 100 indicating how confident you are based on the context>"""

    return prompt


def parse_confidence(response_text):
    """Extract confidence score from LLM response."""
    lines = response_text.strip().split('\n')
    confidence = 50.0  # default
    answer_lines = []

    for line in lines:
        if line.strip().startswith("CONFIDENCE:"):
            try:
                val = line.split(":", 1)[1].strip().replace("%", "")
                confidence = float(val)
                confidence = max(0.0, min(100.0, confidence))
            except Exception:
                pass
        else:
            answer_lines.append(line)

    answer_text = "\n".join(answer_lines).strip()
    return answer_text, confidence


def generate_answer(question, context_chunks, model=None):
    """
    Generate an answer using Ollama.
    Returns: {answer, confidence_score, pages_used}
    """
    if not model:
        model = OLLAMA_MODEL

    if not context_chunks:
        return {
            "answer": "No relevant documents found. Please upload documents first.",
            "confidence_score": 0.0,
            "pages_used": []
        }

    prompt = build_prompt(question, context_chunks)

    try:
        response = ollama.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}]
        )
        raw_answer = response['message']['content']
        answer_text, confidence = parse_confidence(raw_answer)

        pages_used = sorted(set(c["page_num"] for c in context_chunks))

        # Blend confidence with retrieval scores
        avg_retrieval_score = sum(c["score"] for c in context_chunks) / len(context_chunks)
        blended_confidence = (confidence * 0.7 + avg_retrieval_score * 100 * 0.3)
        blended_confidence = round(min(100.0, max(0.0, blended_confidence)), 1)

        return {
            "answer": answer_text,
            "confidence_score": blended_confidence,
            "pages_used": pages_used
        }

    except Exception as e:
        return {
            "answer": f"Error generating answer: {str(e)}. Make sure Ollama is running (`ollama serve`).",
            "confidence_score": 0.0,
            "pages_used": []
        }


def list_available_models():
    """List locally available Ollama models."""
    try:
        models = ollama.list()
        return [m['name'] for m in models.get('models', [])]
    except Exception:
        return []
