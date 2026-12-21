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

// F01: the host can mount, run a bounded block, read state, or probe without feedback.
// The world and its independent randomness do not enter the neuronal action path.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
 input wire [31:0] randoms,input wire flicker,input wire [6:0] index,
 output reg done,output reg [47:0] result);
 localparam WAIT=0,LOAD=1,MOUNT=2,SENSE=3,DECIDE=4,RETURN_Y=5,FEEDBACK=6,COMMIT=7,RESP=8,FETCH=9,WORD=10,STIM=11;
 reg [3:0] st;reg [7:0] op;reg [15:0] mask;reg live,full,probe;
 reg [3:0] cellnum;reg [255:0] payload;
 reg [31:0] age,stock,noise,cycles;reg [2:0] loc,mode;reg [4:0] fuel;reg need1;
 reg [15:0] weather,prior_rng,prior_w;reg [4:0] logged;
 reg [15:0] count,limit,moves,correct,updates,lights,hits,lefts,supplies,forced,extra,overflow;
 reg [47:0] sig,head;reg [47:0] log0[0:23],log1[0:23],log2[0:23],log3[0:23];
 reg [63:0] frames;reg motor,rest,exploring;reg signed [31:0] p0,p1;
 wire [15:0] phase,edge01;wire [31:0] sc0,sc1;wire ack;wire [47:0] word;
 wire ready=stock[4*loc+:4]==0;
 wire tide=(mode!=0)&&(loc==2||loc==5)&&weather[4]&&ready;
 wire [2:0] here=probe?payload[2:0]:loc;
 wire visible=probe?payload[3]:ready;
 wire signal_on=probe?payload[4]:tide;
 function [2:0] object_at;input reg [2:0] p;
  begin case(p)0:object_at=3;1:object_at=6;2:object_at=0;3:object_at=7;4:object_at=2;5:object_at=4;6:object_at=1;default:object_at=5;endcase end
 endfunction
 wire [2:0] obj=object_at(here);
 wire [15:0] col=16'h1111 << {signal_on,obj[2]};
 wire [15:0] row=16'h000f << {obj[1:0],2'b00};
 wire [63:0] view={16'h4218,visible?16'h8421:16'h1842,col,row};
 // Only evaluated for feedback after the action has been latched.
 wire basepol=(loc==0||loc==4||loc==5||loc==7||(loc==3&&age>=320));
 wire altered=tide && (mode==3 ? noise[0] : (mode==4||age<5470||loc!=5));
 wire y=rest?1'b0:(motor^basepol^altered);
 wire hit=!rest && y==need1;wire gain=hit&&ready;
 wire [5:0] next_power=rest ? (fuel==0?6'd6:{1'b0,fuel}+6'd5) : ({1'b0,fuel}-6'd4+(gain?(tide?6'd8:6'd4):6'd0));
 wire [4:0] after_power=next_power>24?5'd24:next_power[4:0];
 function [2:0] travel;input reg [2:0] p;input reg right;input reg [1:0] gust;integer n;
  begin n=p;if(right)n=n+1;else n=n-1;if(gust==0)n=n-1;else if(gust==1)n=n+1;
   if(n<0)travel=0;else if(n>7)travel=7;else travel=n[2:0];end
 endfunction
 wire [2:0] dest=rest?loc:travel(loc,motor,weather[1:0]);
 wire signed [31:0] selected=motor?p1:p0;
 wire good=!rest&&(y?(selected>0):(selected<0));
 wire learn_now=!rest&&mode!=2&&(y?(selected<32768):(selected> -32768));
 wire [7:0] action_op=probe?8'hd3:(rest?8'hd8:8'hd2);
 wire [255:0] sensory={175'd0,probe?payload[5]:need1,11'd0,probe?5'd24:fuel,frames};
 wire [255:0] feedback=(probe||rest)?256'd0:{254'd0,mode==2,y};
 wire [6:0] inner_index=st==FETCH?index-11:0;
 neuron core(.clk(clk),.rst(rst),.start(st==SENSE||st==RETURN_Y||st==FETCH),
  .flags(st==SENSE?8'hd1:action_op),.world(st==SENSE?sensory:feedback),.index(inner_index),
  .write_w(st==LOAD),.restore(st==MOUNT),.wa({op[3:0],cellnum}),.wd(payload[15:0]),.seed_in(payload[47:32]),
  .phase(phase),.watch_w(edge01),.left_s(sc0),.right_s(sc1),.done(ack),.result(word));
 wire [47:0] meta={count,6'd0,gain,good,after_power,fuel,dest,loc,learn_now,tide,ready,need1,y,exploring,rest,motor};
 wire [47:0] mix=meta^{prior_rng,p0}^{p1,weather}^{edge01,stock};
 wire capture=full||count==0||count+1==limit||learn_now||tide||(!rest&&!good);
 wire [4:0] idx=(index-16)>>2;
 integer k;
 always @(posedge clk)begin
  done<=0;
  if(rst)begin st<=WAIT;live<=0;mask<=0;result<=0;end
  else begin
   if(st==STIM||st==SENSE||st==DECIDE||st==RETURN_Y||st==FEEDBACK||st==COMMIT)cycles<=cycles+1'b1;
   case(st)
    WAIT:if(start)begin
     if(index==0)begin
      op<=flags;payload<=world;head<=48'hbad0bad0bad0;st<=RESP;
      count<=0;logged<=0;cycles<=0;sig<=0;moves<=0;correct<=0;updates<=0;lights<=0;hits<=0;lefts<=0;supplies<=0;forced<=0;extra<=0;overflow<=0;
      if(flags[7:4]==4'he)begin
       live<=0;cellnum<=0;st<=LOAD;head<={8'h46,flags,32'd0};
      end else if(flags==8'hf0&&mask==16'hffff&&world[255:144]==112'h31304642&&world[111:108]==0&&world[107:105]<=4&&world[100:96]<=24&&world[63:48]!=0&&world[47:32]!=0&&world[143:112]!=0)begin
       age<=world[31:0];weather<=world[63:48];stock<=world[95:64];fuel<=world[100:96];loc<=world[103:101];need1<=world[104];mode<=world[107:105];noise<=world[143:112];st<=MOUNT;
      end else if(live&&flags==8'hf1&&world[255:17]==0&&world[15:0]>0&&world[15:0]<=4096&&(!world[16]||world[15:0]<=24)&&age<=32'hffffffff-{16'd0,world[15:0]})begin
       full<=world[16];limit<=world[15:0];probe<=0;st<=STIM;
      end else if(live&&flags==8'hf2&&world==0)head<={8'h46,flags,age};
      else if(live&&flags==8'hf3&&world[255:6]==0)begin probe<=1;st<=STIM;end
     end else begin
      done<=1;result<=0;
      if(op==8'hf2&&index>=16&&index<=101)begin done<=0;st<=FETCH;end
      else if(op[7:4]==4'hf)case(index)
       1:result<={4'd0,mode,need1,loc,fuel,weather,phase};
       2:result<={16'd0,noise};3:result<={16'd0,stock};
       4:result<={correct,moves,count};5:result<={hits,lights,updates};6:result<={forced,supplies,lefts};
       7:result<=sig;8:result<={16'd0,cycles};9:result<={extra,overflow,11'd0,logged};
       10:if(op==8'hf3)result<={16'd0,p0};11:if(op==8'hf3)result<={16'd0,p1};
       12:if(op==8'hf3)result<={45'd0,exploring,rest,motor};
       default:if(op==8'hf1&&index>=16&&index<112&&idx<logged)case(index[1:0])
        0:result<=log0[idx];1:result<=log1[idx];2:result<=log2[idx];3:result<=log3[idx];
       endcase
      endcase
     end
    end
    LOAD:begin payload<=payload>>16;cellnum<=cellnum+1'b1;if(cellnum==15)begin mask[op[3:0]]<=1;st<=RESP;end end
    MOUNT:begin head<={8'h46,op,age};live<=1;mask<=0;st<=RESP;end
    FETCH:st<=WORD;
    WORD:if(ack)begin result<=word;done<=1;st<=WAIT;end
    STIM:begin frames<=(!probe&&fuel==0)?64'd0:view;prior_rng<=phase;prior_w<=edge01;st<=SENSE;end
    SENSE:st<=DECIDE;
    DECIDE:if(ack)begin
     if(word[47:40]!=8'h53)st<=RESP;
     else begin motor<=word[0];rest<=word[4];exploring<=word[3];p0<=sc0;p1<=sc1;st<=RETURN_Y;end
    end
    RETURN_Y:st<=FEEDBACK;
    FEEDBACK:if(ack)begin
     if(word[47:40]!=8'h53||(!probe&&!rest&&word[2]==learn_now))st<=RESP;
     else if(probe)begin head<={8'h46,op,age};st<=RESP;end
     else st<=COMMIT;
    end
    COMMIT:begin
     if(capture)begin
      if(logged<24)begin log0[logged]<=meta;log1[logged]<={prior_rng,p0};log2[logged]<={weather,p1};log3[logged]<={noise[15:0],edge01,prior_w};logged<=logged+1'b1;end
      else overflow<=overflow+1'b1;
     end
     sig<={sig[40:0],sig[47:41]}^mix;
     count<=count+1'b1;moves<=moves+(!rest);lefts<=lefts+(!rest&&!motor);correct<=correct+good;updates<=updates+learn_now;
     forced<=forced+(fuel<4);lights<=lights+(tide&&!rest);hits<=hits+(tide&&good);extra<=extra+(gain&&tide);supplies<=supplies+gain;
     for(k=0;k<8;k=k+1)begin
      if(gain&&loc==k)stock[4*k+:4]<=12;
      else if(stock[4*k+:4]!=0)stock[4*k+:4]<=stock[4*k+:4]-1'b1;
     end
     age<=age+1'b1;fuel<=after_power;loc<=dest;if(hit)need1<=!need1;
     weather<=(weather>>1)^(weather[0]?16'hb400:16'd0);
     noise<=(noise>>1)^(noise[0]?32'h80200003:32'd0);
     if(count+1==limit)begin head<={8'h46,op,age+32'd1};st<=RESP;end else st<=STIM;
    end
    RESP:begin result<=head;done<=1;st<=WAIT;end
    default:st<=WAIT;
   endcase
  end
 end
endmodule
`default_nettype wire
