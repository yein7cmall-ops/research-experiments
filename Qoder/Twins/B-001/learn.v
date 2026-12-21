`timescale 1ns/1ps
`default_nettype none
// B-001. One command clocks an unbroken 128 or 256 decisions; UART is idle
// throughout the trajectory, then drains the event RAM. No host stimuli per step.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
 input wire [31:0] randoms,input wire flicker,input wire [6:0] index,
 output reg done,output reg [47:0] result);
 localparam IDLE=0,SENSE=1,CHOOSE=2,OBSERVE=3,COMMIT=4,READLOG=5,REPLY=6,SNAP=7;
 localparam BIRTH=8'ha0,HALF=8'ha1,CONT=8'ha2,TAIL=8'ha3,EXPORT_S=8'ha4,IMPORT_S=8'ha5;
 localparam [31:0] MAGIC=32'h31303042;
 reg [3:0] state;
 reg [15:0] ident,seed,rng,age;
 reg [7:0] wiring,control;
 reg valid,full_log;
 reg [63:0] links; // signed evidence that a (cue, motor) yields resource 1 vs 0
 reg demand,pending,miss;reg [1:0] seen;
 wire [191:0] snapshot={8'h81,seed,control,links,3'd0,seen,miss,pending,demand,wiring,age,rng,ident,MAGIC};
 wire new_ok=world[31:0]==MAGIC&&world[255:80]==0&&world[47:32]!=0&&world[63:48]!=0&&world[79:77]==0;
 wire next_ok=world[31:0]==MAGIC&&world[255:40]==0&&world[39:38]==0&&valid&&age<=16'hff00;
 wire restore_ok=world[31:0]==MAGIC&&world[255:192]==0&&world[191:184]==8'h81&&world[47:32]!=0&&world[63:48]!=0&&world[183:168]!=0&&world[167:165]==0&&world[95:93]==0;
 reg [47:0] logmem[0:255];reg [7:0] write_at,read_at;reg [8:0] remain;
 reg [47:0] record;reg [1:0] cue;reg action,y,blocked,frozen,explore,trying;
 reg signed [7:0] w0,w1;
 reg [5:0] c0,c1;
 wire [7:0] lat0,lat1;
 hh_latency lane0(.drive(c0),.latency(lat0));hh_latency lane1(.drive(c1),.latency(lat1));
 wire [1:0] feature=rng[1:0];
 wire after=age>=128;
 // controls: 0 freeze from birth, 1 freeze after switch, 2 block cue0,
 // 3 block cue2, 4 disable prospective repeat latch, NOT the base demand.
 wire gate=after&&((control[2]&&feature==0)||(control[3]&&feature==2));
 wire intent=!control[4]&&(pending||(miss&&seen[demand]));
 wire signed [7:0] edge0=links[16*feature+:8],edge1=links[16*feature+8+:8];
 function [5:0] drive;
  input reg signed [7:0] w;input reg need1,lock,cut;input reg [1:0] jitter;
  integer v;
  begin
   v={{24{w[7]}},w};if(!need1)v=-v;if(lock)v=v+v;if(cut)v=0;
   v=v+17+jitter;
   if(v<3)drive=3;else if(v>40)drive=40;else drive=v[5:0];
  end
 endfunction
 function [7:0] update;
  input reg signed [7:0] old;input reg obs;
  integer n;
  begin n={{24{old[7]}},old};if(obs)n=n+3;else n=n-3;
   if(n>6)update=8'd6;else if(n< -6)update=8'hfa;else update=n[7:0];
  end
 endfunction
 wire signed [7:0] prior=action?w1:w0;
 wire [7:0] revised=frozen?prior:update(prior,y);
 wire [15:0] next_rng={rng[14:0],rng[15]^rng[13]^rng[12]^rng[10]};
 wire delivered;
 outlet env(.wiring(wiring),.changed(after),.cue(cue),.action(action),.resource(delivered));
 wire success=(y==demand);
 wire [47:0] event_word={frozen,1'b0,c1,blocked,1'b0,c0,revised,w1,w0,explore,success,y,action,trying,demand,cue};
 always @(posedge clk)begin
  done<=0;
  if(rst)begin state<=IDLE;valid<=0;full_log<=0;result<=0;end
  else case(state)
   IDLE:if(start)begin
    result<=48'hbad0bad0bad0;done<=1;
    if(index==0&&(flags==BIRTH||flags==HALF)&&new_ok)begin
     ident<=world[47:32];seed<=world[63:48];rng<=world[63:48];wiring<=world[71:64];control<=world[79:72];
     links<=0;demand<=0;miss<=0;seen<=0;pending<=0;age<=0;valid<=1;full_log<=flags==BIRTH;
     remain<=(flags==BIRTH)?9'd256:9'd128;write_at<=0;done<=0;state<=SENSE;
    end else if(index==0&&flags==CONT&&next_ok)begin
     control<=world[39:32];remain<=128;write_at<=0;done<=0;full_log<=0;state<=SENSE;
    end else if(index==0&&flags==IMPORT_S&&restore_ok)begin
     ident<=world[47:32];rng<=world[63:48];age<=world[79:64];wiring<=world[87:80];
     demand<=world[88];pending<=world[89];miss<=world[90];seen<=world[92:91];links<=world[159:96];
     control<=world[167:160];seed<=world[183:168];valid<=1;full_log<=0;done<=0;state<=SNAP;
    end else if(valid&&((flags==EXPORT_S&&world==MAGIC)||(flags==IMPORT_S&&index!=0&&restore_ok)))begin
     done<=0;state<=SNAP;
    end else if(valid&&((flags==TAIL&&full_log&&world==MAGIC)||
        (index!=0&&((flags==CONT&&next_ok)||((flags==BIRTH||flags==HALF)&&new_ok)))))begin
     read_at<={(flags==TAIL),index};state<=READLOG;done<=0;
    end
   end
   SENSE:begin
    cue<=feature;blocked<=gate;frozen<=control[0]||(control[1]&&after)||(control[5]&&age==136);trying<=intent;
    w0<=edge0;w1<=edge1;explore<=rng[9:7]==0;
    c0<=drive(edge0,demand,intent,gate,rng[3:2]);c1<=drive(edge1,demand,intent,gate,rng[5:4]);state<=CHOOSE;
   end
   CHOOSE:begin action<=(explore||lat0==lat1)?rng[6]:(lat1<lat0);state<=OBSERVE;end
   OBSERVE:begin y<=delivered;state<=COMMIT;end
   COMMIT:begin
    logmem[write_at]<=event_word;
    links[8*{cue,action}+:8]<=revised;
    seen[y]<=1;miss<=!success;pending<=trying&&!success;
    if(success)demand<=!demand;
    age<=age+1'b1;rng<=next_rng;write_at<=write_at+1'b1;remain<=remain-1'b1;
    if(remain==1)begin read_at<=0;state<=READLOG;end else state<=SENSE;
   end
   READLOG:begin record<=logmem[read_at];state<=REPLY;end
   REPLY:begin result<=record;done<=1;state<=IDLE;end
   SNAP:begin
    case(index)
     0:result<=snapshot[47:0];1:result<=snapshot[95:48];2:result<=snapshot[143:96];3:result<=snapshot[191:144];default:result<=0;
    endcase
    done<=1;state<=IDLE;
   end
   default:state<=IDLE;
  endcase
 end
endmodule
`default_nettype wire
