from flask import Flask, render_template, url_for, redirect, flash, jsonify 
from flask_migrate import migrate #extension that handles SQLAlchemy database migrations for Flask applications using Alembic
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, login_user, LoginManager, login_required, logout_user, current_user
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField, TextAreaField, IntegerField
from wtforms.validators import InputRequired, Length, ValidationError, NumberRange, Email
from flask_bcrypt import Bcrypt #using this to hash passwords
from datetime import datetime #to save timestamp of comments
import re
from better_profanity import profanity
import os
from dotenv import load_dotenv

load_dotenv()
# Fetch the API key from the environment variable
api_key = os.getenv("GOOGLE_MAPS_API_KEY")


if not api_key:
    raise ValueError("API key not found. Please set the environment variable 'GOOGLE_MAPS_API_KEY'.")

profanity.CENSOR_WORDSET.remove("slope") #for some reason slope is flagged so we remove it from the list

EMAIL_REGEX = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$' #shows email format

app = Flask(__name__)
bcrypt = Bcrypt(app)
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL")
secret_key = os.getenv("SECRET_KEY")#secret key to seccure session cookie
app.config["SECRET_KEY"] = secret_key  
db = SQLAlchemy(app) #creates database instance

login_manager = LoginManager() #create instance of login manager allows app and flask login to work together
login_manager.init_app(app) #handle loading users from ids
login_manager.login_view = "login"

@login_manager.user_loader #reload user object from user id stored in session
def load_user(user_id): 
    return User.query.get(int(user_id))


class User(db.Model, UserMixin): #Creates our database with 3 collumns for user login, to check if login credentials provide is correct or not instead of having to write a method to do that yourself
    id = db.Column(db.Integer, primary_key = True)
    username = db.Column(db.String(21), nullable=False, unique=True)
    password = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True)

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    restaurant_id = db.Column(db.Integer, db.ForeignKey('restaurant.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    bathroom_rating = db.Column(db.Integer, nullable=False)  # Rating score
    space_rating = db.Column(db.Integer, nullable=False)  # Rating score
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)  # Timestamp for comment, UTC doesnt matter because just showing month and year

    # Add the relationship with User
    user = db.relationship('User', backref=db.backref('comments', lazy=True))


class Restaurant(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(200), nullable=False)  # Address or coordinates
    details = db.Column(db.Text, nullable=True)  # Additional details like wheelchair accessibility, etc.
    latitude = db.Column(db.Float, nullable=False)  # Latitude for Google Maps
    longitude = db.Column(db.Float, nullable=False)  # Longitude for Google Maps
    phone_number = db.Column(db.String(15), nullable = True)
    website = db.Column(db.String(255), nullable =True)
    #category
    avg_space_rating = db.Column(db.Float, nullable=True, default=0.0)
    avg_bathroom_rating = db.Column(db.Float, nullable=True, default=0.0)
    comments = db.relationship('Comment', backref='restaurant', lazy=True)  # Links to comments

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    restaurants = db.relationship('Restaurant', secondary='restaurant_category', backref='categories')

class RestaurantCategory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    restaurant_id = db.Column(db.Integer, db.ForeignKey('restaurant.id'))
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'))


class RegisterForm(FlaskForm): #Form for registering

    username = StringField(validators=[InputRequired(), Length(min =4, max= 21)], 
        render_kw={"placeholder": "Username"})
    
    email = StringField(validators=[InputRequired(), Email(message="Invalid email address"), Length(max=120)], #wtforms.validators lets me ensure lenght of input and if input is an email
        render_kw={"placeholder": "Email"}) #user will see "Email address" inside box before inputting
   
    password = PasswordField(validators=[InputRequired(), Length(min =4, max= 20)], 
        render_kw={"placeholder": "Password"})
    
    submit = SubmitField("Register")

    def validate_username(self, username):
        taken_username = User.query.filter_by(username=username.data).first()
        if taken_username:
            return False
        return True


class LoginForm(FlaskForm):
    identifier = StringField(
        validators=[InputRequired(), Length(min=4, max=120)],
        render_kw={"placeholder": "Username or Email"}
    )
    password = PasswordField(
        validators=[InputRequired(), Length(min=4, max=20)],
        render_kw={"placeholder": "Password"}
    )
    submit = SubmitField("Login")

class CommentForm(FlaskForm): #Form for users to leave comment and rating
    content = TextAreaField('Comment', validators=[InputRequired()], render_kw={"placeholder": "Add your comment..."})
    bathroom_rating = IntegerField('Rating', validators=[InputRequired(), NumberRange(min=1, max=5)], render_kw={"placeholder": "Rate from 1 to 5"})
    space_rating = IntegerField('Rating', validators=[InputRequired(), NumberRange(min=1, max=5)], render_kw={"placeholder": "Rate from 1 to 5"})
    submit = SubmitField('Submit Comment')


@app.route('/')
def index():
    categories = Category.query.all()
    restaurants = Restaurant.query.all()
    if not restaurants:
        return "No restaurants found", 404  # Handle case if no restaurants are found
    
    restaurants_data = [{
        'id': restaurant.id,
        'name': restaurant.name or 'Unknown',
        'latitude': restaurant.latitude or 0.0,
        'longitude': restaurant.longitude or 0.0,
        'avg_space_rating': restaurant.avg_space_rating or 0.0,  # Handle None
        'avg_bathroom_rating': restaurant.avg_bathroom_rating or 0.0,  # Handle None
        'categories': [category.name for category in restaurant.categories]  # Add categories
    } for restaurant in restaurants]
    
    return render_template('index.html', restaurants=restaurants_data, api_key=api_key, categories=categories)



@app.route('/restaurant/<int:restaurant_id>', methods=['GET', 'POST'])
def restaurant(restaurant_id):
    form = CommentForm()
    restaurant = Restaurant.query.get_or_404(restaurant_id)
    
    # Query to join User and Comment tables for specific restaurant
    comments = Comment.query.filter_by(restaurant_id=restaurant_id).join(User).all()

    # Handle new comment submission
    if form.validate_on_submit() and current_user.is_authenticated:
        # Check for profanity
        if profanity.contains_profanity(form.content.data):
            flash("Your comment contains inappropriate language. Please edit and try again.", "danger")
            return redirect(url_for('restaurant', restaurant_id=restaurant_id))
        
        # Add the new comment if no profanity is found
        new_comment = Comment(
            content=form.content.data,
            bathroom_rating=form.bathroom_rating.data,
            space_rating=form.space_rating.data,
            user_id=current_user.id,
            restaurant_id=restaurant_id
        )
        db.session.add(new_comment)
        db.session.commit()
        return redirect(url_for('restaurant', restaurant_id=restaurant_id))

    # Calculate average ratings
    avg_bathroom_rating = db.session.query(db.func.avg(Comment.bathroom_rating)).filter_by(restaurant_id=restaurant_id).scalar()
    avg_space_rating = db.session.query(db.func.avg(Comment.space_rating)).filter_by(restaurant_id=restaurant_id).scalar()

    #updates restaurant avg rating
    restaurant.avg_bathroom_rating = avg_bathroom_rating or 0.0
    restaurant.avg_space_rating = avg_space_rating or 0.0
    db.session.commit()

    # Pass all comments, user info, and ratings to the template
    return render_template(
        'restaurant.html', 
        restaurant=restaurant, 
        form=form, 
        comments=comments, 
        avg_bathroom_rating=avg_bathroom_rating, 
        avg_space_rating=avg_space_rating
    )



@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        identifier = form.identifier.data
        password = form.password.data

        # Check if identifier is an email or username
        if re.match(EMAIL_REGEX, identifier):
            user = User.query.filter_by(email=identifier).first()
        else:
            user = User.query.filter_by(username=identifier).first()

        # Authenticate user
        if user and bcrypt.check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('index'))
        else:
            flash("You are not logged in please enter valid username/email or password.", "danger")
    return render_template('login.html', form=form)



@app.route('/register', methods=['GET', 'POST'])
def register():
    form = RegisterForm()

    if form.validate_on_submit():
        # Check if username or email already exists
        taken_username = User.query.filter_by(username=form.username.data).first()
        taken_email = User.query.filter_by(email=form.email.data).first()
        if taken_username:
            flash("Username is taken, please enter another one.", "danger")
            return render_template('register.html', form=form)
        if taken_email:
            flash("Email is already registered.", "danger")
            return render_template('register.html', form=form)
        if profanity.contains_profanity(form.username.data):
            flash("Your username contains inappropriate language. Please edit and try again.", "danger")
            return render_template('register.html', form=form)
        
        # hash password + create a new user
        hashed_password = bcrypt.generate_password_hash(form.password.data).decode('utf-8')
        new_user = User(username=form.username.data, email=form.email.data, password=hashed_password)
        db.session.add(new_user)
        db.session.commit()
        flash("Registration successful! Please login.", "success")
        return redirect(url_for('login'))
    
    for field, errors in form.errors.items(): #flashing invalid email wasnt working, validationn was built
        for error in errors:                  #into the form so this just displays any error messages built into form for example, invalid email.
            flash(error, "danger")

    return render_template('register.html', form=form)




@app.route('/logout', methods=['GET', 'POST'])
@login_required
def logout():
    logout_user()
    #flash("You have been logged out!"), this is flashing on restaurant.html page so remove for now as not needed.
    return redirect(url_for('index'))

    
@app.route('/about', methods=['GET', 'POST'])
def about():
    return render_template('about.html')

@app.route('/submit', methods=['GET', 'POST'])
def submit():
    return render_template('submit.html')

@app.route('/privacy', methods=['GET', 'POST'])
def privacy():
    return render_template('privacy.html')

from flask import render_template, redirect, url_for, request, flash
from flask_login import current_user, login_required


if __name__ == '__main__':
    with app.app_context():
        # Only create the tables if they don't exist already
        db.create_all()  # Recreate all tables if they don't exist

        print("Database and tables are ready.")
    
    app.run()



