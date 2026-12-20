import {createApp} from 'vue'
import App from './App.vue'
import './style.css'
const boot=()=>createApp(App).mount('#app')
if((window as any).pywebview?.api)boot()
else window.addEventListener('pywebviewready',boot,{once:true})
