class Mic extends AudioWorkletProcessor {
  constructor(){
    super()
    this.pcm=new Int16Array(512)
    this.i=0
    this.on=true
    this.port.onmessage=()=>{
      this.on=false
      if(this.i) this.port.postMessage(this.pcm.slice(0,this.i).buffer)
      this.port.postMessage(null)
    }
  }
  process(inputs){
    if(!this.on) return false
    for(const x of inputs[0][0]||[]){
      this.pcm[this.i++]=Math.round(Math.max(-1,Math.min(1,x))*32767)
      if(this.i===512){ this.port.postMessage(this.pcm.buffer); this.i=0 }
    }
    return true
  }
}
registerProcessor('mic',Mic)
