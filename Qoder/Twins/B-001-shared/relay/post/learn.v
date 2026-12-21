`timescale 1ns/1ps
`default_nettype none
// K01. One source and three synchronized copies of a listener snapshot.
// Receiver inputs: birth only, clocked token only, or post-disconnect challenge only.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
 input wire [31:0] randoms,input wire flicker,input wire [6:0] index,
 output reg done,output reg [47:0] result);
 localparam WAITING=0,BIRTH=1,ACT=2,UPDATE=3,VERIFY=4,SEND=5,WIPE=6,CHECK=7,ASK=8,COMMIT=9,REPLY=10;
 localparam TRAIN=8'h90,EXAM=8'h91,TALK=8'h92,CUT=8'h93,TEST=8'h94;
 reg [3:0] st;reg [7:0] op;reg [2:0] stage;reg [6:0] k;reg [47:0] history[0:95];
 reg [47:0] route;reg [215:0] questions;reg decision,cut_ok;
 wire go=st==WAITING&&start&&index==0;
 wire birth=go&&flags==TRAIN&&(stage==0||stage==5)&&world[255:96]==0&&world[15:0]!=0&&world[31:16]!=0;
 wire erase=rst||st==WIPE||stage>=4;
 wire [3:0] x=(st==SEND)?k[4:1]:(st==VERIFY&&k>=16)?(k[3:0]):k[3:0];
 wire [3:0] y=(x==5)?0:(x==11)?6:x+1'b1;
 wire obs,env_empty,a_empty,choice,check_choice;wire [15:0] arng;
 wire signed [7:0] p0,p1,v0,v1;wire [5:0] msg;
 source_world apparatus(clk,erase&&!birth,birth,world[47:32],x,decision,obs,env_empty);
 source_agent teacher(clk,erase&&!birth,birth,st==UPDATE,world[15:0],x,y,k>=16,k[0],decision,obs,
   choice,check_choice,arng,p0,p1,v0,v1,msg,a_empty);
 wire tx=st==SEND&&stage==2;wire [5:0] live_symbol=tx?msg:6'd63;
 wire [3:0] dest=route[4*k[4:1]+:4];
 wire [5:0] shuffled=tx?{dest,msg[1:0]}:6'd63;
 wire [8:0] prompt=(st==ASK||st==COMMIT)?questions[8:0]:9'd0;
 wire [3:0] row=index[3:0]-4'd2;
 wire [15:0] w0,w1,w2,r0,r1,r2;wire [4:0] n0,n1,n2;
 wire [7:0] d0,d1,d2;wire m0,m1,m2,clear0,clear1,clear2;
 listener normal(clk,birth,st==BIRTH,tx,st==WIPE,st==ASK,world[31:16],k[3:0],row,live_symbol,prompt,k[3:0],w0,r0,n0,d0,m0,clear0);
 listener silent(clk,birth,st==BIRTH,tx,st==WIPE,st==ASK,world[31:16],k[3:0],row,6'd63,prompt,k[3:0],w1,r1,n1,d1,m1,clear1);
 listener mixed(clk,birth,st==BIRTH,tx,st==WIPE,st==ASK,world[31:16],k[3:0],row,shuffled,prompt,k[3:0],w2,r2,n2,d2,m2,clear2);
 wire aligned=(r0==r1)&&(r0==r2)&&(n0==n1)&&(n0==n2);
 wire isolated=a_empty&&env_empty&&!tx&&live_symbol==63&&shuffled==63&&route==0&&!decision;
 reg [47:0] outword;
 always @*begin
  outword=0;
  if(index==1)outword={26'b0,aligned,n0,r0};
  else if(index>=2&&index<14)outword={w2,w1,w0};
  else if(index==14)outword={32'b0,arng};
  else if(index>=16&&index<112)begin
   if(op==TRAIN||(op==EXAM&&index<44)||((op==TALK||op==TEST)&&index<40)||op==CUT)outword=history[index-16];
  end
 end
 always @(posedge clk)begin
  done<=0;
  if(rst)begin st<=WAITING;stage<=0;op<=0;k<=0;decision<=0;route<=0;questions<=0;cut_ok<=0;result<=0;end
  else case(st)
   WAITING:if(start)begin
    if(index!=0)begin result<=outword;done<=1;end
    else begin
     k<=0;op<=flags;result<=48'hbad0bad0bad0;done<=1;
     if(birth)begin st<=BIRTH;stage<=0;route<=world[95:48];decision<=0;questions<=0;cut_ok<=0;done<=0;end
     else if(flags==EXAM&&stage==1&&world==0)begin st<=VERIFY;done<=0;end
     else if(flags==TALK&&stage==2&&world==0)begin st<=SEND;done<=0;end
     else if(flags==CUT&&stage==3&&world==0)begin st<=WIPE;route<=0;decision<=0;questions<=0;done<=0;end
     else if(flags==TEST&&stage==4&&cut_ok&&isolated&&world[255:216]==0)begin
      st<=ASK;questions<=world[215:0];done<=0;
     end
    end
   end
   BIRTH:begin k<=k+1'b1;if(k==11)begin k<=0;st<=ACT;end end
   ACT:begin decision<=choice;st<=UPDATE;end
   UPDATE:begin
    history[k]<={8'b0,arng,p1,p0,2'b0,obs,decision,x};k<=k+1'b1;st<=ACT;
    if(k==95)begin stage<=1;st<=REPLY;end
   end
   VERIFY:begin
    history[k]<={16'b0,v1,v0,5'b0,check_choice,x[0],k>=16,y,x};k<=k+1'b1;
    if(k==27)begin stage<=2;st<=REPLY;end
   end
   SEND:begin
    history[k]<={30'b0,shuffled,6'd63,live_symbol};k<=k+1'b1;
    if(k==23)begin stage<=3;st<=REPLY;end
   end
   WIPE:begin history[k]<=0;k<=k+1'b1;if(k==95)st<=CHECK;end
   CHECK:begin cut_ok<=isolated&&clear0&&clear1&&clear2&&questions==0&&aligned&&n0==24;stage<=4;st<=REPLY;end
   ASK:begin
    if(prompt[3:0]>=12||prompt[7:4]>=12||!isolated)begin result<=48'hbad0bad0bad0;done<=1;st<=WAITING;end
    else st<=COMMIT;
   end
   COMMIT:begin
    history[k]<={12'b0,m2,d2,m1,d1,m0,d0,prompt};questions<=questions>>9;k<=k+1'b1;st<=ASK;
    if(k==23)begin stage<=5;st<=REPLY;end
   end
   REPLY:begin
    result<={16'h4b31,op,5'd0,stage,3'd0,n0,5'b0,aligned,isolated,cut_ok};done<=1;st<=WAITING;
   end
  endcase
 end
endmodule
`default_nettype wire
