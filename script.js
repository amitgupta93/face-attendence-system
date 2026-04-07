document.getElementById("loginForm").addEventListener("submit", function(e){

e.preventDefault()

let username = document.getElementById("username").value
let password = document.getElementById("password").value

let storedUser = localStorage.getItem(username)

if(storedUser){

let userData = JSON.parse(storedUser)

if(password === userData.password){

if(userData.role === "admin"){
window.location.href="admin_dashboard.html"
}
else{
window.location.href="user_dashboard.html"
}

}

else{
document.getElementById("message").innerText="Wrong Password"
}

}

else{
document.getElementById("message").innerText="User not found"
}

})

const ctx = document.getElementById('attendanceChart');

function openAttendance(){

document.getElementById("attendanceSection").style.display="block";

}

function capturePhoto(){

document.getElementById("status").innerText="Capturing Photo...";
window.open("http://127.0.0.1:5000/capture");

}

function trainModel(){

document.getElementById("status").innerText="Training Model...";
window.open("http://127.0.0.1:5000/train");

}

function startCamera(){

document.getElementById("status").innerText="Starting Camera...";
window.open("http://127.0.0.1:5000/attendance");

}