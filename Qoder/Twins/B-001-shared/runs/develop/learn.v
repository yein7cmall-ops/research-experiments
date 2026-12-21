`timescale 1ns/1ps
`default_nettype none
// S01. The only persistent adaptive array is W[post,pre]. No route table,
// no family variable, no task schedule or oracle. Episode boundaries clear
// electrical traces, NOT weights. UART 'sense' contains no outcome field.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
 input wire [31:0] randoms,input wire flicker,input wire [6:0] index,
 output reg done,output reg [47:0] result);
 localparam CLEAR=8'hd0,SENSE=8'hd1,OUTCOME=8'hd2,CANCEL=8'hd3,SAVE=8'hd4,RESTORE=8'hd5,READ=8'hd6;
 localparam WAITING=0,INIT=1,ACC=2,STORE=3,ADVANCE=4,DEPLOY=5,DECIDE=6,PLASTIC=7,RETURN=8,COPY=9;
 reg [3:0] st;
 reg [79:0] w[0:15],saved[0:15];
 reg [15:0] rng,age,saved_rng,saved_age,mask;
 reg started,saved_ok,pending,demand,swap,quiet,forget,executed,returned,freeze;
 reg [63:0] frames;
 reg [2:0] tick;
 reg [3:0] pre,post;
 reg [95:0] h,next_h,hist[0:3];
 reg [15:0] local_enable;
 reg signed [9:0] sum0,sum1;
 reg signed [13:0] score0,score1;
 reg signed [9:0] out0[0:15],out1[0:15];
 reg [5:0] drive0,drive1;wire [7:0] lat0,lat1;
 hh_latency m0(.drive(drive0),.latency(lat0));hh_latency m1(.drive(drive1),.latency(lat1));
 wire signed [5:0] source=h[6*pre+:6];
 wire eligible=(source>=2 || source<= -2)&&!mask[pre];
 wire signed [4:0] syn=w[post][5*pre+:5];
 wire signed [9:0] ext={{5{syn[4]}},syn};
 wire signed [9:0] part0=!eligible?10'sd0:(source[5]?-ext:ext);
 // Fixed efferent phase D_i*D_j, not an independently learned motor bank.
 wire signed [9:0] part1=(pre[0]^post[0]) ? -part0:part0;
 wire signed [5:0] step;
 cellstep unit0(.previous(h[6*post+:6]),.lateral(sum0),.stimulus(frames[post]),.disable_feedback(quiet),.forget(forget),.activity(step));
 // The signed sensory projection (++--) tiles every four cells. No cell group is named.
 wire signed [13:0] u0={{4{sum0[9]}},sum0},u1={{4{sum1[9]}},sum1};
 wire signed [13:0] s0=swap?score1:score0,s1=swap?score0:score1;
 function [5:0] current;
  input reg signed [13:0] v;input reg desired;integer a,b;
  begin a={{18{v[13]}},v};if(!desired)a=-a;
   if(a<0)b=-(((-a)+7)>>3);else b=(a+7)>>3;
   if(b>18)current=38;else if(b< -16)current=4;else current=b+20;
  end
 endfunction
 wire exploration=rng[9:7]==0;
 wire motor=exploration||lat0==lat1?rng[6]:(lat1<lat0);
 wire phase=executed^swap;
 wire signed [9:0] potential=phase?out1[post]:out0[post];
 wire positive=returned^post[1];
 wire plastic=positive ? (potential<=10'sd8) : (potential>= -10'sd8);
 wire inc=positive^source[5]^(phase&&(pre[0]^post[0]));
 wire [15:0] next_rng={rng[14:0],rng[15]^rng[13]^rng[12]^rng[10]};
 reg [15:0] edits;
 reg [7:0] op;
 reg [47:0] header;
 wire [6:0] t=index-36;
 wire [3:0] row=index[4:1]-4'd2;
 reg [47:0] view;
 always @* begin
  view=0;
  if(index==0)view=header;
  else if(index==1)view={8'h52,op,age,rng};
  else if(index==2&&op==SENSE)view={lat1,lat0,4'b0,drive1,drive0,16'b0};
  else if(index==3&&op==OUTCOME)view={16'b0,edits,local_enable};
  else if(index>=4&&index<36)view={4'hd,row,index[0]?w[row][79:40]:w[row][39:0]};
  else if(index>=36&&index<44&&(op==SENSE||op==OUTCOME))view=t[0]?hist[t[2:1]][95:48]:hist[t[2:1]][47:0];
  else if(index>=48&&index<64&&(op==SENSE||op==OUTCOME))view={28'b0,out1[index[3:0]],out0[index[3:0]]};
 end
 always @(posedge clk)begin
  done<=0;
  if(rst)begin st<=WAITING;started<=0;saved_ok<=0;pending<=0;age<=0;rng<=1;header<=0;result<=0;op<=0;end
  else case(st)
   WAITING:if(start)begin
    if(index!=0)begin result<=view;done<=1;end else begin
     op<=flags;post<=0;pre<=0;header<=48'hbad0bad0bad0;st<=RETURN;
     case(flags)
      CLEAR:if(world[255:16]==0&&world[15:0]!=0)begin
       st<=INIT;started<=1;rng<=world[15:0];age<=0;pending<=0;saved_ok<=0;header<=48'h5300000000d0;
      end
      SENSE:if(started&&!pending&&world[255:84]==0)begin
       frames<=world[63:0];mask<=world[79:64];demand<=world[80];swap<=world[81];quiet<=world[82];forget<=world[83];
       tick<=0;h<=0;sum0<=0;sum1<=0;score0<=0;score1<=0;st<=ACC;
      end
      OUTCOME:if(pending&&world[255:2]==0)begin
       returned<=world[0];freeze<=world[1];st<=PLASTIC;edits<=0;local_enable<=0;
      end
      CANCEL:if(pending&&world==0)begin pending<=0;header<=48'h5300000000d3;end
      SAVE,RESTORE:if(started&&!pending&&world==0&&(flags==SAVE||saved_ok))begin st<=COPY;header<={8'h53,32'b0,flags};end
      READ:if(started&&world==0)header<=48'h5300000000d6;
      // A destructive test of the working copy only. SAVE remains isolated.
      8'hd7:if(started&&!pending&&saved_ok&&world==0)begin st<=INIT;rng<=1;age<=0;header<=48'h5300000000d7;end
     endcase
    end
   end
   INIT:begin w[post]<=0;if(post==15)st<=RETURN;post<=post+1'b1;end
   COPY:begin
    if(op==SAVE)begin saved[post]<=w[post];saved_rng<=rng;saved_age<=age;saved_ok<=1;end
    else begin w[post]<=saved[post];rng<=saved_rng;age<=saved_age;end
    post<=post+1'b1;if(post==15)st<=RETURN;
   end
   ACC:begin
    sum0<=sum0+part0;sum1<=sum1+part1;pre<=pre+1'b1;
    if(pre==15)st<=STORE;
   end
   STORE:begin
    if(tick<4)next_h[6*post+:6]<=step;
    else begin
     out0[post]<=sum0;out1[post]<=sum1;
     score0<=post[1]?score0-u0:score0+u0;
     score1<=post[1]?score1-u1:score1+u1;
    end
    sum0<=0;sum1<=0;post<=post+1'b1;
    if(post!=15)st<=ACC;else if(tick<4)st<=ADVANCE;else st<=DEPLOY;
   end
   ADVANCE:begin
    hist[tick[1:0]]<=next_h;h<=next_h;tick<=tick+1'b1;frames<=frames>>16;st<=ACC;
   end
   DEPLOY:begin drive0<=current(s0,demand);drive1<=current(s1,demand);st<=DECIDE;end
   DECIDE:begin
    pending<=1;executed<=motor;
    header<={8'h53,4'b0,s1,s0,4'b0,exploration,swap,demand,motor};st<=RETURN;
   end
   PLASTIC:begin
    if(plastic&&!freeze)local_enable[post]<=1;
    if(plastic&&!freeze&&eligible)begin
     if(inc&&syn<15)begin w[post][5*pre+:5]<=syn+1'b1;edits<=edits+1'b1;end
     else if(!inc&&syn> -15)begin w[post][5*pre+:5]<=syn-1'b1;edits<=edits+1'b1;end
    end
    pre<=pre+1'b1;
    if(pre==15)begin post<=post+1'b1;
     if(post==15)begin age<=age+1'b1;rng<=next_rng;pending<=0;st<=RETURN;header<={8'h53,37'b0,freeze,returned,executed};end
    end
   end
   RETURN:begin result<=header;done<=1;st<=WAITING;end
   default:st<=WAITING;
  endcase
 end
endmodule
`default_nettype wire
