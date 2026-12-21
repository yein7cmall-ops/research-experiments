`timescale 1ns/1ps
`default_nettype none
// Unchanged L01 decision and update path. Mount is possible only while quiescent.
module neuron(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
 input wire [6:0] index, input wire write_w,restore,input wire [7:0] wa,input wire [15:0] wd,seed_in,
 output wire [15:0] phase,watch_w,output wire [31:0] left_s,right_s,
 output reg done,output reg [47:0] result);
 localparam IDLE=0,INIT=1,EDGE=2,MUL=3,ACC=4,DRIVE=5,PICK=6,CHANGE=7,COPY=8,REPLY=9;
 reg [3:0] st;reg [7:0] op,addr;
 reg signed [15:0] w[0:255],saved[0:255];
 reg [15:0] rng,age,srng,sage;
 reg live,pending,valid,demand,side,linear,motor,y,frozen;
 reg [63:0] samples;reg [47:0] head;
 reg signed [31:0] p0,p1;
 reg signed [8:0] f,b;reg signed [15:0] weight;
 reg signed [24:0] mul0,mul1;
 wire [3:0] i=addr[7:4],j=addr[3:0];
 wire [3:0] a={samples[48+i],samples[32+i],samples[16+i],samples[i]};
 wire [3:0] z={samples[48+j],samples[32+j],samples[16+j],samples[j]};
 wire signed [8:0] forward,reverse;
 eligibility normal(z,a,linear,forward);eligibility backward(a,z,linear,reverse);
 wire signed [8:0] used=(motor^side)?b:f;
 wire signed [16:0] delta={{8{used[8]}},used};
 wire signed [16:0] wide={weight[15],weight};
 wire signed [16:0] nextw=y?wide+delta:wide-delta;
 wire signed [31:0] s0=side?p1:p0,s1=side?p0:p1;
 function [5:0] current;
  input reg signed [31:0] val;input reg d;integer r,t;
  begin r=d?val:-val;if(r<0)t=-(((-r)+8191)>>13);else t=(r+8191)>>13;
   if(t>18)current=38;else if(t< -16)current=4;else current=20+t;end
 endfunction
 reg [5:0] d0,d1;wire [7:0] l0,l1;
 hh_latency lane0(.drive(d0),.latency(l0));hh_latency lane1(.drive(d1),.latency(l1));
 wire explore=rng[9:7]==0;
 wire choice=(explore||l0==l1)?rng[6]:(l1<l0);
 // Body counters are simulation data only. No power-management or actuator pins.
 reg [4:0] reserve;reg resting;
 wire [5:0] rest_drive=6'd36-{1'b0,reserve};
 wire [7:0] rest_latency;
 hh_latency rest_lane(.drive(rest_drive),.latency(rest_latency));
 wire pause_now=reserve<4 || (explore ? (&rng[5:4]) : (rest_latency<l0 && rest_latency<l1));
 wire signed [31:0] observed=motor?s1:s0;
 wire confident=world[0] ? (observed>=32'sd32768) : (observed<= -32'sd32768);
 wire [7:0] base=(index-5)*3;
 assign phase=rng;assign watch_w=w[1];assign left_s=p0;assign right_s=p1;
 always @(posedge clk)begin
  done<=0;
  if(rst)begin st<=IDLE;pending<=0;live<=0;valid<=0;result<=0;end
  else if(write_w)w[wa]<=wd;
  else if(restore)begin st<=IDLE;live<=1;valid<=0;pending<=0;age<=0;rng<=seed_in;end
  else case(st)
   IDLE:if(start)begin
    if(index!=0)begin
     done<=1;result<=0;
     if(index==1)result<={8'h52,op,age,rng};
     else if(index==2&&op==8'hd1)result<={16'b0,s0};
     else if(index==3&&op==8'hd1)result<={16'b0,s1};
     else if(index==4&&op==8'hd1)result<={20'b0,l1,l0,d1,d0};
     else if(index>=5&&index<90)result<={w[base+8'd2],w[base+8'd1],w[base]};
     else if(index==90)result<={32'd0,w[255]};
    end else begin
     addr<=0;op<=flags;st<=REPLY;head<=48'hbad0bad0bad0;
     case(flags)
      8'hd0:if(world[255:16]==0&&world[15:0]!=0)begin
       st<=INIT;live<=1;valid<=0;pending<=0;age<=0;rng<=world[15:0];head<=48'h5300000000d0;end
      8'hd1:if(live&&!pending&&world[255:81]==0&&world[79:64]<=24)begin
       reserve<=world[68:64];samples<=world[63:0];demand<=world[80];side<=0;linear<=0;p0<=0;p1<=0;st<=EDGE;end
      8'hd2:if(pending&&!resting&&world[255:2]==0)begin y<=world[0];frozen<=world[1]||confident;st<=EDGE;end
      8'hd8:if(pending&&resting&&world==0)begin
       pending<=0;age<=age+1'b1;rng<={rng[14:0],rng[15]^rng[13]^rng[12]^rng[10]};head<=48'h5300000000d8;end
      8'hd3:if(pending&&world==0)begin pending<=0;head<=48'h5300000000d3;end
      8'hd4,8'hd5:if(live&&!pending&&world==0&&(flags==8'hd4||valid))begin st<=COPY;head<={8'h53,32'b0,flags};end
      8'hd7:if(live&&!pending&&world==0&&valid)begin st<=INIT;age<=0;rng<=1;head<=48'h5300000000d7;end
     endcase
    end
   end
   INIT:begin w[addr]<=0;addr<=addr+1'b1;if(addr==255)st<=REPLY;end
   COPY:begin
    if(op==8'hd4)begin saved[addr]<=w[addr];srng<=rng;sage<=age;valid<=1;end
    else begin w[addr]<=saved[addr];rng<=srng;age<=sage;end
    addr<=addr+1'b1;if(addr==255)st<=REPLY;
   end
   EDGE:begin f<=forward;b<=reverse;weight<=w[addr];st<=(op==8'hd1) ? MUL : CHANGE;end
   MUL:begin mul0<=weight*f;mul1<=weight*b;st<=ACC;end
   ACC:begin
    p0<=p0+{{7{mul0[24]}},mul0};p1<=p1+{{7{mul1[24]}},mul1};
    addr<=addr+1'b1;st<=addr==255?DRIVE:EDGE;
   end
   DRIVE:begin d0<=current(s0,demand);d1<=current(s1,demand);st<=PICK;end
   PICK:begin motor<=choice;resting<=pause_now;pending<=1;head<={8'h53,35'b0,pause_now,explore,side,demand,choice};st<=REPLY;end
   CHANGE:begin
    if(!frozen)begin
     if(nextw>17'sd32767)w[addr]<=16'h7fff;
     else if(nextw< -17'sd32767)w[addr]<=16'h8001;
     else w[addr]<=nextw[15:0];
    end
    addr<=addr+1'b1;st<=EDGE;
    if(addr==255)begin
     age<=age+1'b1;rng<={rng[14:0],rng[15]^rng[13]^rng[12]^rng[10]};pending<=0;
     head<={8'h53,37'b0,frozen,y,motor};st<=REPLY;
    end
   end
   REPLY:begin result<=head;done<=1;st<=IDLE;end
   default:st<=IDLE;
  endcase
 end
endmodule
`default_nettype wire
