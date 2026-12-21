`timescale 1ns/1ps
`default_nettype none
// B-001.life3 on the same two-lane policy. Physical position and independent
// disturbance have their own registers; neither is wired to either motor drive.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
 input wire [31:0] randoms,input wire flicker,input wire [6:0] index,
 output reg done,output reg [47:0] result);
 localparam IDLE=0,SENSE=1,CHOOSE=2,OBSERVE=3,COMMIT=4,READLOG=5,REPLY=6,SNAP=7,ACT=8,PROBEOUT=9;
 localparam NEW=8'hb0,PUT=8'hb1,GET=8'hb2,RUN=8'hb3,AUX=8'hb5,PROBE=8'hb6;
 localparam [31:0] MAGIC=32'h33303042;
 reg [3:0] state;
 reg [15:0] ident,seed,rng,age,weather;
 reg [2:0] position,scene;reg [7:0] wiring;
 reg valid,logged,probing;reg [7:0] length;
 reg [127:0] links;
 reg demand,pending,miss,previous;reg [1:0] seen;
 wire [255:0] snapshot={weather,8'h83,links,2'b0,previous,seen,miss,pending,demand,seed,age,rng,ident,wiring,2'd0,position,scene,16'h3342};
 wire birth_ok=world[31:0]==MAGIC&&world[255:88]==0&&world[47:32]!=0&&world[63:48]!=0&&world[79:64]!=0;
 wire import_ok=world[15:0]==16'h3342&&world[239:232]==8'h83&&world[255:240]!=0&&world[47:32]!=0&&world[63:48]!=0&&world[95:80]!=0&&world[103:102]==0&&world[23:22]==0;
 wire [2:0] requested=world[34:32];wire [1:0] change=world[36:35];wire [15:0] event_t=world[63:48];
 wire [7:0] amount=world[65:64]==1 ? 8'd16 : world[65:64]==2 ? 8'd112 : 8'd128;
 wire run_ok=valid&&age<=240&&world[31:0]==MAGIC&&world[255:66]==0&&world[65:64]!=3&&(requested<=3||requested==6)&&change!=3&&world[39:37]==0;
 reg [47:0] logmem[0:127],auxmem[0:127];reg [6:0] write_at,read_at;
 reg [47:0] record;reg [3:0] cue;reg proposed,action,y,explore,trying,forced,clutch;
 reg signed [7:0] w0,w1;reg [5:0] c0,c1;wire [7:0] lat0,lat1;
 hh_latency lane0(.drive(c0),.latency(lat0));hh_latency lane1(.drive(c1),.latency(lat1));
 // Fixed landmarks: one visible object per site. The same action at different
 // sites reaches different objects. No directional bonus, no target identifiers.
 function [3:0] object_at;input reg [2:0] p;
 begin case(p)0:object_at=3;1:object_at=6;2:object_at=0;3:object_at=7;4:object_at=2;5:object_at=4;6:object_at=1;default:object_at=5;endcase end
 endfunction
 function [2:0] travel;input reg [2:0] p;input reg right;input reg [1:0] gust;integer n;
 begin n=p;if(right)n=n+1;else n=n-1;
 if(gust==0)n=n-1;else if(gust==1)n=n+1;
 if(n<0)travel=0;else if(n>7)travel=7;else travel=n[2:0];end
 endfunction
 wire [2:0] arrival=scene==6?travel(position,clutch?proposed:action,weather[1:0]):position;
 wire [15:0] next_weather={weather[0],weather[15:1]}^(weather[0]?16'h3400:16'd0);
 wire [3:0] a=wiring[3:0],flip=wiring[7:4];
 wire [3:0] axis={2'b00,age[1:0]^seed[1:0]};
 wire [3:0] side=(scene==3&&!age[4])?8:4;
 wire [3:0] feature=probing?object_at(index[3:1]):scene==6?object_at(position):scene==0?{2'b0,rng[1:0]}:axis+(age[2]?side:0);
 wire [3:0] anchor=a^(((scene==2||scene==3)&&!age[4])?4'd3:4'd0);
 wire [3:0] side_rule=scene==3?(anchor^{age[6:4],1'b0}^4'd14):anchor;
 wire [3:0] mapping=scene==0?(age>=128?a^flip:a):scene==6?(cue[2]?a^4'd10:a^4'd5):(cue[3:2]==0?anchor:side_rule);
 wire switch_on=(age==event_t);
 wire intent=!probing&&(pending||(miss&&seen[demand]));
 wire need1=probing?index[0]:demand;
 wire [3:0] first_weight=links[8*feature+:4],second_weight=links[8*feature+4+:4];
 wire signed [7:0] edge0={{4{first_weight[3]}},first_weight},edge1={{4{second_weight[3]}},second_weight};
 function [5:0] drive;
  input reg signed [7:0] w;input reg need1,lock;input reg [1:0] jitter;integer v;
  begin v={{24{w[7]}},w};if(!need1)v=-v;if(lock)v=v+v;
   v=v+17+jitter;
   if(v<3)drive=3;else if(v>40)drive=40;else drive=v[5:0];end
 endfunction
 function [7:0] update;
  input reg signed [7:0] old;input reg obs;integer n;
  begin n={{24{old[7]}},old};if(obs)n=n+3;else n=n-3;
   if(n>6)update=8'd6;else if(n< -6)update=8'hfa;else update=n[7:0];end
 endfunction
 wire signed [7:0] prior=action?w1:w0;
 wire [7:0] revised=update(prior,y);
 wire [15:0] next_rng={rng[14:0],rng[15]^rng[13]^rng[12]^rng[10]};
 wire delivered;
 outlet device(.wiring({4'b0,mapping}),.changed(1'b0),.cue(cue[1:0]),.action(action),.resource(delivered));
 wire success=(y==demand);
 wire [47:0] event_word={1'b0,cue[3],c1,1'b0,cue[2],c0,revised,w1,w0,explore,success,y,action,trying,demand,cue[1:0]};
 wire [47:0] env_word={4'd0,scene,clutch,forced,proposed,arrival,position,weather,rng};
 always @(posedge clk)begin
  done<=0;
  if(rst)begin state<=IDLE;valid<=0;logged<=0;result<=0;probing<=0;end
  else case(state)
   IDLE:if(start)begin
    result<=48'hbad0bad0bad0;done<=1;
    if(index==0&&flags==NEW&&birth_ok)begin
     ident<=world[47:32];seed<=world[63:48];rng<=world[63:48];age<=0;weather<=world[79:64];wiring<=world[87:80];position<=3;scene<=0;
     links<=0;demand<=0;miss<=0;seen<=0;pending<=0;previous<=0;valid<=1;logged<=0;done<=0;state<=SNAP;
    end else if(index==0&&flags==PUT&&import_ok)begin
     ident<=world[47:32];rng<=world[63:48];age<=world[79:64];seed<=world[95:80];
     demand<=world[96];pending<=world[97];miss<=world[98];seen<=world[100:99];previous<=world[101];links<=world[231:104];
     weather<=world[255:240];wiring<=world[31:24];position<=world[21:19];scene<=world[18:16];
     valid<=1;logged<=0;done<=0;state<=SNAP;
    end else if(valid&&((flags==GET&&world==MAGIC)||(index!=0&&(flags==NEW||flags==PUT))))begin done<=0;state<=SNAP;
    end else if(index==0&&flags==RUN&&run_ok)begin
     scene<=requested;wiring<=world[47:40];length<=amount;probing<=0;logged<=1;write_at<=0;done<=0;state<=SENSE;
    end else if(valid&&flags==PROBE&&world==MAGIC)begin
     if(index<16)begin probing<=1;done<=0;state<=SENSE;end else result<=0;
    end else if(valid&&logged&&((flags==AUX&&world==MAGIC)||(index!=0&&flags==RUN)))begin
     if(index<length)begin read_at<=index;state<=READLOG;done<=0;end else result<=0;
    end
   end
   SENSE:begin
    cue<=feature;forced<=!probing&&switch_on&&change!=0;clutch<=!probing&&switch_on&&change==2;trying<=intent;
    w0<=edge0;w1<=edge1;explore<=!probing&&rng[9:7]==0;
    c0<=drive(edge0,need1,intent,rng[3:2]);c1<=drive(edge1,need1,intent,rng[5:4]);state<=CHOOSE;
   end
   CHOOSE:begin proposed<=(explore||lat0==lat1)?rng[6]:(lat1<lat0);state<=ACT;end
   ACT:begin action<=proposed^forced;state<=probing?PROBEOUT:OBSERVE;end
   PROBEOUT:begin result<={8'h93,w1,w0,2'b0,c1,2'b0,c0,2'b0,action,need1,cue};done<=1;probing<=0;state<=IDLE;end
   OBSERVE:begin y<=delivered;state<=COMMIT;end
   COMMIT:begin
    logmem[write_at]<=event_word;auxmem[write_at]<=env_word;
    links[4*{cue,action}+:4]<=revised[3:0];
    previous<=action;seen[y]<=1;miss<=!success;pending<=trying&&!success;
    if(success)demand<=!demand;
    age<=age+1'b1;rng<=next_rng;weather<=next_weather;position<=arrival;write_at<=write_at+1'b1;
    if(write_at==length-1'b1)begin read_at<=0;state<=READLOG;end else state<=SENSE;
   end
   READLOG:begin record<=flags==AUX?auxmem[read_at]:logmem[read_at];state<=REPLY;end
   REPLY:begin result<=record;done<=1;state<=IDLE;end
   SNAP:begin
    case(index)
     0:result<=snapshot[47:0];1:result<=snapshot[95:48];2:result<=snapshot[143:96];3:result<=snapshot[191:144];4:result<=snapshot[239:192];5:result<={32'd0,snapshot[255:240]};default:result<=0;
    endcase
    done<=1;state<=IDLE;
   end
   default:state<=IDLE;
  endcase
 end
endmodule
`default_nettype wire
