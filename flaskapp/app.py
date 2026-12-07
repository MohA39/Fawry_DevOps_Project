
from flask import Flask, render_template, request, redirect, session, jsonify, url_for
from flaskext.mysql import MySQL
from prometheus_flask_exporter import PrometheusMetrics
import os


class PrefixMiddleware:
    # The ingress sends requests as /flask/..., so strip the prefix and set
    # SCRIPT_NAME so url_for() builds links with /flask in front.
    # Requests without the prefix (probes, NodePort, debug pod) still work.
    def __init__(self, wsgi_app, prefix):
        self.wsgi_app = wsgi_app
        self.prefix = prefix.rstrip('/')

    def __call__(self, environ, start_response):
        path = environ.get('PATH_INFO', '')
        if self.prefix and (path == self.prefix or path.startswith(self.prefix + '/')):
            environ['SCRIPT_NAME'] = self.prefix
            environ['PATH_INFO'] = path[len(self.prefix):] or '/'
        return self.wsgi_app(environ, start_response)


app = Flask(__name__)
app.wsgi_app = PrefixMiddleware(app.wsgi_app, os.environ.get('URL_PREFIX', '/flask'))

# exposes /metrics for prometheus
metrics = PrometheusMetrics(app)

# Secret key must be provided through an environment variable
app.secret_key = os.environ['FLASK_SECRET_KEY']

# MySQL configuration
mysql = MySQL()

app.config['MYSQL_DATABASE_USER'] = os.environ['MYSQL_DATABASE_USER']
app.config['MYSQL_DATABASE_PASSWORD'] = os.environ['MYSQL_DATABASE_PASSWORD']
app.config['MYSQL_DATABASE_DB'] = os.environ['MYSQL_DATABASE_DB']
app.config['MYSQL_DATABASE_HOST'] = os.environ['MYSQL_DATABASE_HOST']

mysql.init_app(app)


# Home page
@app.route("/")
def main():
    return render_template('index.html')


# Show signup page
@app.route('/showSignUp')
def showSignUp():
    return render_template('signup.html')


# Register a new user
@app.route('/signUp', methods=['POST'])
def signUp():
    conn = None
    cursor = None

    try:
        name = request.form.get('inputName', '').strip()
        email = request.form.get('inputEmail', '').strip()
        password = request.form.get('inputPassword', '')

        if not name or not email or not password:
            return jsonify({'error': 'Please fill in all fields.'}), 400

        if len(name) > 100:
            return jsonify({'error': 'Name must be 100 characters or fewer.'}), 400

        if len(email) > 100:
            return jsonify({'error': 'Email must be 100 characters or fewer.'}), 400

        if len(password) > 255:
            return jsonify({'error': 'Password must be 255 characters or fewer.'}), 400

        conn = mysql.connect()
        cursor = conn.cursor()

        cursor.callproc('sp_createUser', (name, email, password))
        result = cursor.fetchall()

        if result:
            conn.rollback()
            return jsonify({'error': str(result[0][0])}), 409

        conn.commit()

        return jsonify({'message': 'User created successfully!'})

    except Exception:
        if conn:
            conn.rollback()

        app.logger.exception('Signup failed')
        return jsonify({'error': 'Signup failed. Please try again.'}), 500

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# Show signin page
@app.route('/showSignIn')
def showSignin():
    return render_template('signin.html')


# Validate user login
@app.route('/validateLogin', methods=['POST'])
def validateLogin():
    conn = None
    cursor = None

    try:
        username = request.form.get('inputEmail', '').strip()
        password = request.form.get('inputPassword', '')

        if not username or not password:
            return render_template(
                'error.html',
                error='Please enter your email and password.'
            )

        conn = mysql.connect()
        cursor = conn.cursor()

        cursor.callproc('sp_validateLogin', (username,))
        data = cursor.fetchall()

        if data and data[0][3] == password:
            session.clear()
            session['user'] = data[0][0]
            return redirect(url_for('userHome'))

        return render_template(
            'error.html',
            error='Wrong Email address or Password'
        )

    except Exception:
        app.logger.exception('Login failed')
        return render_template(
            'error.html',
            error='Unable to log in. Please try again.'
        )

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# User home page
@app.route('/userHome')
def userHome():
    if session.get('user'):
        return render_template('userHome.html')

    return render_template('error.html', error='Unauthorized Access')


# Logout
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('main'))


# Show add wish page
@app.route('/showAddWish')
def showAddWish():
    if session.get('user'):
        return render_template('addWish.html')

    return render_template('error.html', error='Unauthorized Access')


# Add a new wish
@app.route('/addWish', methods=['POST'])
def addWish():
    conn = None
    cursor = None

    try:
        if not session.get('user'):
            return render_template('error.html', error='Unauthorized Access')

        title = request.form.get('inputTitle', '').strip()
        description = request.form.get('inputDescription', '').strip()
        user = session.get('user')

        if not title or not description:
            return render_template(
                'error.html',
                error='Please fill in all fields.'
            )

        if len(title) > 45:
            return render_template(
                'error.html',
                error='Title must be 45 characters or fewer.'
            )

        if len(description) > 5000:
            return render_template(
                'error.html',
                error='Description must be 5000 characters or fewer.'
            )

        conn = mysql.connect()
        cursor = conn.cursor()

        cursor.callproc('sp_addWish', (title, description, user))
        conn.commit()

        return redirect(url_for('userHome'))

    except Exception:
        if conn:
            conn.rollback()

        app.logger.exception('Adding wish failed')
        return render_template('error.html', error='Unable to add wish.')

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# Get wishes belonging to the logged-in user
@app.route('/getWish')
def getWish():
    conn = None
    cursor = None

    try:
        if not session.get('user'):
            return jsonify({'error': 'Unauthorized Access'}), 401

        user = session.get('user')

        conn = mysql.connect()
        cursor = conn.cursor()

        cursor.callproc('sp_GetWishByUser', (user,))
        wishes = cursor.fetchall()

        wishes_list = []

        for wish in wishes:
            wishes_list.append({
                'Id': wish[0],
                'Title': wish[1],
                'Description': wish[2],
                'Date': wish[4]
            })

        return jsonify(wishes_list)

    except Exception:
        app.logger.exception('Getting wishes failed')
        return jsonify({'error': 'Unable to retrieve wishes.'}), 500

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5002, debug=False)
