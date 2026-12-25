"use strict";
const form=document.querySelector("#login-form"), error=document.querySelector("#login-error");
form.addEventListener("submit",async e=>{
  e.preventDefault();error.hidden=true;
  const button=form.querySelector("button");button.disabled=true;
  try{
    const res=await fetch("/api/login",{method:"POST",headers:{"Content-Type":"application/json","X-Comet-Local":"1"},body:JSON.stringify({access_key:new FormData(form).get("access_key")})});
    if(!res.ok){const data=await res.json();throw Error(typeof data.detail==="string"?data.detail:"Sign-in failed.")}
    location.assign("/");
  }catch(ex){error.textContent=ex.message;error.hidden=false;button.disabled=false}
});
