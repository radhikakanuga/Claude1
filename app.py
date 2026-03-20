import os
import uuid
from datetime import datetime, timezone, timedelta

from flask import Flask, render_template, request, redirect, url_for, jsonify, make_response
from flask_socketio import SocketIO, join_room, emit

from models import init_db, create_poll, get_poll, get_results, cast_vote, is_poll_expired, get_all_polls

app = Flask(__name__)
app.secret_key = os.urandom(24)
socketio = SocketIO(app)


def get_voter_id():
    """Get or create a unique voter ID stored in a cookie."""
    voter_id = request.cookies.get("voter_id")
    if not voter_id:
        voter_id = uuid.uuid4().hex
    return voter_id


@app.route("/")
def index():
    polls = get_all_polls()
    for poll in polls:
        poll["expired"] = is_poll_expired(poll)
    return render_template("index.html", polls=polls)


@app.route("/create", methods=["GET", "POST"])
def create():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        poll_type = request.form.get("poll_type", "single")
        options = [o.strip() for o in request.form.getlist("options") if o.strip()]
        expires_in = request.form.get("expires_in", "")

        if not title or len(options) < 2:
            return render_template(
                "create.html",
                error="Please provide a title and at least 2 options.",
            )

        expires_at = None
        if expires_in:
            hours = int(expires_in)
            expires_at = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()

        poll_id = create_poll(title, description, poll_type, options, expires_at)
        return redirect(url_for("view_poll", poll_id=poll_id))

    return render_template("create.html")


@app.route("/poll/<poll_id>")
def view_poll(poll_id):
    result = get_poll(poll_id)
    if not result:
        return render_template("404.html"), 404
    poll, options = result
    poll["expired"] = is_poll_expired(poll)
    results = get_results(poll_id)
    total_votes = sum(r["vote_count"] for r in results)

    voter_id = get_voter_id()
    # Check if this voter already voted
    from models import get_db
    conn = get_db()
    has_voted = conn.execute(
        "SELECT id FROM votes WHERE poll_id = ? AND voter_id = ?",
        (poll_id, voter_id),
    ).fetchone() is not None
    conn.close()

    response = make_response(
        render_template(
            "poll.html",
            poll=poll,
            options=options,
            results=results,
            total_votes=total_votes,
            has_voted=has_voted,
        )
    )
    response.set_cookie("voter_id", voter_id, max_age=365 * 24 * 3600)
    return response


@app.route("/poll/<poll_id>/vote", methods=["POST"])
def vote(poll_id):
    result = get_poll(poll_id)
    if not result:
        return jsonify({"error": "Poll not found"}), 404

    poll, options = result
    if is_poll_expired(poll):
        return jsonify({"error": "This poll has expired"}), 400

    voter_id = get_voter_id()

    if poll["poll_type"] == "multi":
        option_ids = request.form.getlist("option_ids", type=int)
    else:
        option_id = request.form.get("option_id", type=int)
        option_ids = [option_id] if option_id else []

    if not option_ids:
        return jsonify({"error": "No option selected"}), 400

    valid_option_ids = {o["id"] for o in options}
    if not all(oid in valid_option_ids for oid in option_ids):
        return jsonify({"error": "Invalid option"}), 400

    success = cast_vote(poll_id, option_ids, voter_id)
    if not success:
        return jsonify({"error": "You have already voted"}), 400

    # Broadcast updated results via WebSocket
    results = get_results(poll_id)
    total_votes = sum(r["vote_count"] for r in results)
    socketio.emit(
        "results_update",
        {"results": results, "total_votes": total_votes},
        room=poll_id,
    )

    response = make_response(redirect(url_for("view_poll", poll_id=poll_id)))
    response.set_cookie("voter_id", voter_id, max_age=365 * 24 * 3600)
    return response


@socketio.on("join_poll")
def on_join(data):
    poll_id = data.get("poll_id")
    if poll_id:
        join_room(poll_id)


if __name__ == "__main__":
    init_db()
    socketio.run(app, debug=True, host="0.0.0.0", port=5000)
