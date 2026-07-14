"""REST auth endpoints for the API-only backend.

These replace the former server-rendered ``/auth/*`` HTML routes. They contain no
HTML and never establish a session themselves — vizsciflow-frontend is the sole
session authority. The frontend calls these to verify credentials / mutate
accounts, then does its own ``login_user`` against the shared session cookie,
which this backend reads (``_user_id``) to authenticate subsequent data calls.
"""
from __future__ import annotations

import os
import logging

from flask import request, jsonify
from flask_login import login_required, current_user

from . import main
from .. import db
from ..managers.usermgr import usermanager
from ..managers.datamgr import datamanager
from ..util import Utility


def _user_dict(u) -> dict:
    return {
        'id': u.id,
        'username': u.username,
        'email': u.email,
        'confirmed': bool(getattr(u, 'confirmed', True)),
        'permissions': u.role.permissions if getattr(u, 'role', None) else 0,
    }


def _body():
    return request.get_json(silent=True) or request.form


def _allocate_storage(user) -> None:
    for ds in datamanager.get_datasources(active=True):
        try:
            fs = Utility.create_fs(ds)
            if not fs:
                continue
            if ds.type == 'gfs':
                userpath = 'Libraries/' + user.username
            else:
                userpath = os.path.join('/' + ds.user, user.username) if ds.user else '/' + user.username
            if not fs.exists(userpath):
                fs.makedirs(userpath)
        except Exception as e:
            logging.error(f'Storage allocation on {ds.name} failed: {e}')


@main.route('/api/auth/verify', methods=['POST'])
def api_auth_verify():
    """Verify email + password. Returns the user on success; sets no session."""
    data = _body()
    try:
        user = usermanager.get_by_email(data.get('email'))
    except Exception as e:
        return jsonify(ok=False, error=str(e))
    if user is None or not user.verify_password(data.get('password') or ''):
        return jsonify(ok=False, error='Invalid username or password')
    return jsonify(ok=True, user=_user_dict(user))


@main.route('/api/auth/cas', methods=['POST'])
def api_auth_cas():
    """Validate a usask CAS ticket; auto-provisions the user (SSO)."""
    from ..auth import cas
    data = _body()
    try:
        _, username, _ = cas.validate(data.get('service'), data.get('ticket'))
    except Exception as e:
        return jsonify(ok=False, error=str(e))
    if not username:
        return jsonify(ok=False, error='Invalid ticket')
    user = usermanager.get_by_username(username)
    if not user:
        user = usermanager.create_user(username=username, oid=1)
        db.session.add(user)
        db.session.commit()
        _allocate_storage(user)
    return jsonify(ok=True, user=_user_dict(user))


@main.route('/api/auth/register', methods=['POST'])
def api_auth_register():
    data = _body()
    email = (data.get('email') or '').strip()
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    if usermanager.get_by_email(email):
        return jsonify(ok=False, error='Email already registered.')
    if usermanager.get_by_username(username):
        return jsonify(ok=False, error='Username already in use.')
    try:
        user = usermanager.create_user(email=email, username=username, password=password)
        db.session.add(user)
        db.session.commit()
        _allocate_storage(user)
        return jsonify(ok=True, user=_user_dict(user))
    except Exception as e:
        db.session.rollback()
        logging.error(f'Registration error: {e}')
        return jsonify(ok=False, error='Registration error')


@main.route('/api/auth/reset-request', methods=['POST'])
def api_auth_reset_request():
    from ..email import send_email
    user = usermanager.get_by_email(_body().get('email'))
    if user:
        token = user.generate_reset_token()
        try:
            send_email(user.email, 'Reset Your Password',
                       'auth/email/reset_password', user=user, token=token)
        except Exception as e:
            logging.error(f'reset email failed: {e}')
    # Always report ok so we don't disclose which emails are registered.
    return jsonify(ok=True)


@main.route('/api/auth/reset', methods=['POST'])
def api_auth_reset():
    data = _body()
    user = usermanager.get_by_email(data.get('email'))
    if user is None:
        return jsonify(ok=False, error='Unknown email address.')
    if user.reset_password(data.get('token'), data.get('password')):
        db.session.commit()
        return jsonify(ok=True)
    return jsonify(ok=False, error='Invalid or expired reset link.')


@main.route('/api/auth/change-password', methods=['POST'])
@login_required
def api_auth_change_password():
    data = _body()
    if current_user.verify_and_update_password(data.get('old_password') or '', data.get('password') or ''):
        db.session.commit()
        return jsonify(ok=True)
    return jsonify(ok=False, error='Invalid password.')


@main.route('/api/auth/change-email-request', methods=['POST'])
@login_required
def api_auth_change_email_request():
    from ..email import send_email
    data = _body()
    if not current_user.verify_password(data.get('password') or ''):
        return jsonify(ok=False, error='Invalid email or password.')
    new_email = (data.get('email') or '').strip()
    if usermanager.get_by_email(new_email):
        return jsonify(ok=False, error='Email already registered.')
    token = current_user.generate_email_change_token(new_email)
    try:
        send_email(new_email, 'Confirm your email address',
                   'auth/email/change_email', user=current_user, token=token)
    except Exception as e:
        logging.error(f'change-email email failed: {e}')
    return jsonify(ok=True)


@main.route('/api/auth/change-email/<token>', methods=['POST'])
@login_required
def api_auth_change_email(token):
    if current_user.change_email(token):
        db.session.commit()
        return jsonify(ok=True)
    return jsonify(ok=False, error='Invalid request.')


@main.route('/api/auth/confirm/<token>', methods=['POST'])
@login_required
def api_auth_confirm(token):
    if current_user.confirm(token):
        db.session.commit()
        return jsonify(ok=True)
    return jsonify(ok=False, error='The confirmation link is invalid or has expired.')
