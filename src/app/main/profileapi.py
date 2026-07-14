"""REST endpoints backing the profile pages that vizsciflow-frontend renders.

No HTML — JSON only. The frontend fetches this data and renders user.html,
edit_profile.html, workflow.html, followers.html.
"""
from __future__ import annotations

from flask import request, jsonify
from flask_login import login_required, current_user

from . import main
from .. import db
from ..managers.usermgr import usermanager
from ..managers.workflowmgr import workflowmanager
from ..decorators import admin_required
from ..objectmodel.models.rdb import Role


def _count(rel) -> int:
    try:
        return rel.count()
    except Exception:
        return 0


def _profile_dict(u) -> dict:
    return {
        'id': u.id,
        'username': u.username,
        'name': u.name,
        'location': u.location,
        'email': u.email,
        'about_me': u.about_me,
        'member_since': u.member_since.isoformat() if u.member_since else None,
        'last_seen': u.last_seen.isoformat() if u.last_seen else None,
        'confirmed': bool(getattr(u, 'confirmed', True)),
        'role_id': u.role_id,
        'is_administrator': bool(u.role and u.role.permissions == 0xff),
        'post_count': _count(getattr(u, 'posts', None)),
    }


@main.route('/api/profile/<username>', methods=['GET'])
def api_profile(username):
    u = usermanager.get_by_username(username)
    if u is None:
        return jsonify(ok=False, error='Unknown user'), 404
    return jsonify(ok=True, user=_profile_dict(u))


@main.route('/api/profile/me', methods=['GET', 'POST'])
@login_required
def api_profile_me():
    if request.method == 'POST':
        data = request.get_json(silent=True) or request.form
        current_user.name = data.get('name')
        current_user.location = data.get('location')
        current_user.about_me = data.get('about_me')
        db.session.add(current_user)
        db.session.commit()
        return jsonify(ok=True, username=current_user.username)
    return jsonify(ok=True, user=_profile_dict(current_user))


@main.route('/api/profile/<int:id>/admin', methods=['GET', 'POST'])
@login_required
@admin_required
def api_profile_admin(id):
    u = usermanager.get_or_404(id)
    if request.method == 'POST':
        data = request.get_json(silent=True) or request.form
        u.email = data.get('email')
        u.username = data.get('username')
        u.confirmed = bool(data.get('confirmed'))
        role = usermanager.get_role(data.get('role'))
        if role:
            u.role = role
        u.name = data.get('name')
        u.location = data.get('location')
        u.about_me = data.get('about_me')
        db.session.add(u)
        db.session.commit()
        return jsonify(ok=True, username=u.username)
    payload = _profile_dict(u)
    payload['roles'] = [{'id': r.id, 'name': r.name}
                        for r in Role.query.order_by(Role.name).all()]
    return jsonify(ok=True, user=payload)


@main.route('/api/workflow/<int:id>', methods=['GET'])
def api_workflow_meta(id):
    wf = workflowmanager.first(id=id)
    if wf is None:
        return jsonify(ok=False, error='Unknown workflow'), 404
    owner = getattr(wf, 'user', None)
    return jsonify(ok=True, workflow={
        'id': wf.id,
        'name': getattr(wf, 'name', None),
        'owner': owner.username if owner else None,
    })
