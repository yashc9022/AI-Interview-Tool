import os
from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from openai import OpenAI
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.secret_key = "supersecretkey"  # Change this in production

# OpenAI client
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Create one assistant globally
assistant = client.beta.assistants.create(
    name="AI Interviewer",
    instructions="You are a helpful interviewer who asks one question at a time.",
    model="gpt-4o-mini"
)
ASSISTANT_ID = assistant.id


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/submit_role", methods=["POST"])
def submit_role():
    session.clear()  # reset old session

    session["role"] = request.form["role"]
    session["exp"] = int(request.form["exp"])
    session["level"] = request.form["level"]
    session["skills"] = request.form.getlist("skills")
    session["questions_asked"] = []

    # Create a new thread for this interview
    thread = client.beta.threads.create()
    session["thread_id"] = thread.id
    session["assistant_id"] = ASSISTANT_ID

    print("\nDEBUG: New Interview Setup")
    print(" Role:", session["role"])
    print(" Exp:", session["exp"])
    print(" Skills:", session["skills"])
    print(" Level:", session["level"])
    print(" Thread ID:", thread.id)
    print(" Assistant ID:", ASSISTANT_ID)

    return redirect(url_for("interview"))


@app.route("/interview")
def interview():
    return render_template("interview.html")


@app.route("/get_next_question", methods=["POST"])
def get_next_question():
    try:
        user_response = request.json.get("response", "")
        question_count = len(session.get("questions_asked", []))

        print("\nDEBUG: get_next_question → count:", question_count)
        question = take_interview(question_count, user_response)

        return jsonify({"question": question})

    except Exception as e:
        print("ERROR in get_next_question:", e)
        return jsonify({"error": str(e)}), 500


@app.route("/stop_interview", methods=["POST"])
def stop_interview():
    """Clears the session and redirects user to homepage."""
    session.clear()
    return jsonify({"redirect": url_for("index")})


def take_interview(question_count, response):
    thread_id = session.get("thread_id")
    assistant_id = session.get("assistant_id")
    if not thread_id or not assistant_id:
        raise Exception("Thread or assistant not initialized. Restart interview setup.")

    role = session.get("role")
    exp = session.get("exp")
    level = session.get("level")
    skills = ", ".join(session.get("skills", [])) or "Not provided"

    if question_count == 0:
        content = (
            f"Start the interview by asking an easy question for a {level} {role} "
            f"with {exp} years of experience. Focus on fundamentals."
        )
    else:
        content = (
            f'Candidate last said: "{response}". '
            f"Now ask a new question, adjusting difficulty based on that response. "
            f"Target skills: {skills}. Tailor to {exp} years exp, {level} level."
        )

    print("DEBUG: Sending prompt →", content[:120], "...")

    # Send message to thread
    client.beta.threads.messages.create(
        thread_id=thread_id,
        role="user",
        content=content
    )

    # Run assistant
    run = client.beta.threads.runs.create(
        thread_id=thread_id,
        assistant_id=assistant_id
    )

    # Poll until done
    while True:
        run = client.beta.threads.runs.retrieve(thread_id=thread_id, run_id=run.id)
        if run.status == "completed":
            break
        elif run.status == "failed":
            raise Exception(f"Run failed: {run}")

    # Fetch messages
    messages = client.beta.threads.messages.list(thread_id=thread_id)

    for msg in messages.data:
        if msg.assistant_id:
            text_parts = [c.text.value for c in msg.content if c.type == "text"]
            if text_parts:
                question = " ".join(text_parts)
                session["questions_asked"].append(question)
                return question

    raise Exception("No question generated.")


if __name__ == "__main__":
    app.run(debug=True)
