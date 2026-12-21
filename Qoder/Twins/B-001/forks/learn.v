`timescale 1ns/1ps
`default_nettype none
// B-001 0x82: 16 cue channels, 2 motors. Same signed evidence, needs and
// HH race as 0x81. Page boundaries, not arbitrary in-flight cycles, are checkpoints.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
 input wire [31:0] randoms,input wire flicker,input wire [6:0] index,
 output reg done,output reg [47:0] result);
 localparam IDLE=0,SENSE=1,CHOOSE=2,OBSERVE=3,COMMIT=4,READLOG=5,REPLY=6,SNAP=7;
 localparam NEW=8'hb0,PUT=8'hb1,GET=8'hb2,RUN=8'hb3,TAIL=8'hb4;
 localparam [31:0] MAGIC=32'h32303042;
 reg [3:0] state;
 reg [15:0] ident,seed,rng,age;
 reg valid,full_log;
 reg [127:0] links;
 reg demand,pending,miss,previous;reg [1:0] seen;
 wire [239:0] snapshot={8'h82,links,2'b0,previous,seen,miss,pending,demand,seed,age,rng,ident,MAGIC};
 wire birth_ok=world[31:0]==MAGIC&&world[255:64]==0&&world[47:32]!=0&&world[63:48]!=0;
 wire import_ok=world[31:0]==MAGIC&&world[255:240]==0&&world[239:232]==8'h82&&world[47:32]!=0&&world[63:48]!=0&&world[95:80]!=0&&world[103:102]==0;
 wire run_ok=valid && age<=128 && world[31:0]==MAGIC && world[255:64]==0 && world[34:32]<=5 && world[36:35]!=3;
 reg [47:0] logmem[0:255];reg [7:0] write_at,read_at;reg [8:0] remain;
 reg [47:0] record;reg [3:0] cue;reg action,y,skip,explore,trying,flipped;
 reg signed [7:0] w0,w1;
 reg [5:0] c0,c1;
 wire [7:0] lat0,lat1;
 hh_latency lane0(.drive(c0),.latency(lat0));hh_latency lane1(.drive(c1),.latency(lat1));
 // External experiment controls apply ONLY to the environment / intervention.
 // 0 legacy, 1 stable, 2 volatile, 3 rich, 4 common, 5 contingent.
 wire [2:0] env=world[34:32];wire [1:0] change=world[36:35];
 wire [3:0] a=world[43:40],flip=world[47:44];wire [15:0] event_t=world[63:48];
 wire [3:0] axis={2'b00,age[1:0]^seed[1:0]};
 wire [3:0] side=(env==4)?12:((env==3&& !age[4])?8:4);
 wire [3:0] feature=env==0?{2'b0,rng[1:0]}:env==5?{2'b0,rng[1:0]^{1'b0,previous}}:axis+(age[2]?side:0);
 wire [3:0] anchor=env==4?(a^4'd5):((env==2||env==3)&&!age[4])?(a^4'd3):a;
 wire [3:0] side_rule=env==3?(anchor^{age[6:4],1'b0}^4'd14):env==4?(a^4'd10):anchor;
 wire [3:0] mapping=(env==0||env==5)?(age>=128?a^flip:a):(cue[3:2]==0?anchor:side_rule);
 wire switch_on=(age==event_t);
 wire intent=pending||(miss&&seen[demand]);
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
 wire [7:0] revised=skip?prior:update(prior,y);
 wire [15:0] next_rng={rng[14:0],rng[15]^rng[13]^rng[12]^rng[10]};
 wire delivered;
 outlet device(.wiring({4'b0,mapping}),.changed(1'b0),.cue(cue[1:0]),.action(action),.resource(delivered));
 wire success=(y==demand);
 wire [47:0] event_word={skip,cue[3],c1,flipped,cue[2],c0,revised,w1,w0,explore,success,y,action,trying,demand,cue[1:0]};
 always @(posedge clk)begin
  done<=0;
  if(rst)begin state<=IDLE;valid<=0;full_log<=0;result<=0;end
  else case(state)
   IDLE:if(start)begin
    result<=48'hbad0bad0bad0;done<=1;
    if(index==0&&flags==NEW&&birth_ok)begin
     ident<=world[47:32];seed<=world[63:48];rng<=world[63:48];age<=0;
     links<=0;demand<=0;miss<=0;seen<=0;pending<=0;previous<=0;valid<=1;full_log<=0;done<=0;state<=SNAP;
    end else if(index==0&&flags==PUT&&import_ok)begin
     ident<=world[47:32];rng<=world[63:48];age<=world[79:64];seed<=world[95:80];
     demand<=world[96];pending<=world[97];miss<=world[98];seen<=world[100:99];previous<=world[101];links<=world[231:104];
     valid<=1;full_log<=0;done<=0;state<=SNAP;
    end else if(valid&&((flags==GET&&world==MAGIC)||(index!=0&&(flags==NEW||flags==PUT))))begin done<=0;state<=SNAP;
    end else if(index==0&&flags==RUN&&run_ok)begin
     full_log<=world[37];remain<=world[37]?9'd256:9'd128;write_at<=0;done<=0;state<=SENSE;
    end else if(valid&&((flags==TAIL&&full_log&&world==MAGIC)||(index!=0&&flags==RUN)))begin
     read_at<={(flags==TAIL),index};state<=READLOG;done<=0;
    end
   end
   SENSE:begin
    cue<=feature;skip<=switch_on&&change==2;flipped<=switch_on&&change==1;trying<=intent;
    w0<=edge0;w1<=edge1;explore<=rng[9:7]==0;
    c0<=drive(edge0,demand,intent,rng[3:2]);c1<=drive(edge1,demand,intent,rng[5:4]);state<=CHOOSE;
   end
   CHOOSE:begin action<=(explore||lat0==lat1)?rng[6]:(lat1<lat0);state<=OBSERVE;end
   OBSERVE:begin y<=delivered^flipped;state<=COMMIT;end
   COMMIT:begin
    logmem[write_at]<=event_word;
    if(!skip)links[4*{cue,action}+:4]<=revised[3:0];
    previous<=action;seen[y]<=1;miss<=!success;pending<=trying&&!success;
    if(success)demand<=!demand;
    age<=age+1'b1;rng<=next_rng;write_at<=write_at+1'b1;remain<=remain-1'b1;
    if(remain==1)begin read_at<=0;state<=READLOG;end else state<=SENSE;
   end
   READLOG:begin record<=logmem[read_at];state<=REPLY;end
   REPLY:begin result<=record;done<=1;state<=IDLE;end
   SNAP:begin
    case(index)
     0:result<=snapshot[47:0];1:result<=snapshot[95:48];2:result<=snapshot[143:96];3:result<=snapshot[191:144];4:result<=snapshot[239:192];default:result<=0;
    endcase
    done<=1;state<=IDLE;
   end
   default:state<=IDLE;
  endcase
 end
endmodule
`default_nettype wire
