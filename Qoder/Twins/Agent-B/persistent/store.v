`timescale 1ns/1ps
`default_nettype none
// Two journals, 5 pages per slot; the first page is written LAST with the commit stamp.
// Never write on boot. Unknown nonempty areas are not available to this design.
module store #(parameter integer QUARTER=125, WAIT_CYCLES=600000)(input wire clk,rst,save,reload,
 input wire [1023:0] current,output reg [1023:0] restored,output reg restore,ready,valid,failed,locked,
 output reg [31:0] generation,output reg active,output reg [1:0] blank,output reg [1:0] good,
 inout wire scl,sda);
 localparam [63:0] MAGIC=64'h3257505453415645;
 localparam [31:0] COMMIT=32'hc39a75e1;
 reg [4:0] st;
 reg [23:0] pause_count;
 reg [2:0] num;
 reg slot,writing,go;
 reg [255:0] tx,header; wire [255:0] rx;
 wire done,bad;
 reg [1023:0] data;
 reg [31:0] gen;
 reg [15:0] crc;
 reg [7:0] off;
 reg [2:0] wi;
 reg empty;
 wire [3:0] offset=slot ? 4'd5 : 4'd0;
 wire [3:0] index=offset+{1'b0,num};
 page #(.QUARTER(QUARTER)) ee(.clk(clk),.rst(rst),.go(go),.wr(writing),.index(index),.tx(tx),.rx(rx),.done(done),.err(bad),.scl(scl),.sda(sda));
 function [15:0] advance;
  input reg [15:0] prev; input reg [7:0] v; integer j; reg [15:0] t;
  begin t=prev^{v,8'b0};for(j=0;j<8;j=j+1)t=t[15] ? ((t<<1)^16'h1021) : (t<<1);advance=t;end
 endfunction
 wire [1055:0] stream={gen,data};
 wire [7:0] datum=stream[off*8+:8];
 wire [255:0] sealed={64'h0,COMMIT,~crc,crc,~gen,gen,MAGIC};
 wire recognized=header[63:0]==MAGIC;
 wire acceptable=recognized&&(header==sealed)&&gen!=0;
 localparam BOOT=0,DELAY=1,READ=2,RWAIT=3,CRC=4,VALIDATE=5,IDLE=6,WRITE=7,WWAIT=8,SETTLE=9,VERIFY=10,VWAIT=11,FAULT=12,REPORT=13;
 always @(posedge clk)begin
  go<=0;restore<=0;
  if(rst)begin st<=BOOT;ready<=0;failed<=0;valid<=0;generation<=0;locked<=0;end
  else case(st)
   BOOT:begin ready<=0;valid<=0;locked<=0;failed<=0;generation<=0;blank<=0;good<=0;active<=0;slot<=0;num<=0;empty<=1;writing<=0;pause_count<=WAIT_CYCLES;st<=DELAY;end
   DELAY:if(pause_count==0)st<=READ;else pause_count<=pause_count-1'b1;
   READ:begin go<=1;st<=RWAIT;end
   RWAIT:if(done)begin
    if(bad)st<=FAULT;
    else begin
     if(!(&rx))empty<=0;
     case(num)
      0:begin header<=rx;gen<=rx[95:64];end
      1:data[255:0]<=rx;
      2:data[511:256]<=rx;
      3:data[767:512]<=rx;
      4:data[1023:768]<=rx;
     endcase
     if(num==4)begin off<=0;crc<=16'hffff;st<=CRC;end
     else begin num<=num+1'b1;st<=READ;end
    end
   end
   CRC:begin crc<=advance(crc,datum);if(off==131)st<=writing ? WRITE : VALIDATE;else off<=off+1'b1;end
   VALIDATE:begin
    blank[slot]<=empty;good[slot]<=acceptable;
    if(!empty&&!recognized)locked<=1;
    if(acceptable&&(!valid||gen>generation))begin active<=slot;valid<=1;restored<=data;generation<=gen;end
    if(!slot)begin slot<=1;num<=0;empty<=1;st<=READ;end else st<=REPORT;
   end
   REPORT:begin restore<=valid;st<=IDLE;end
   IDLE:begin ready<=1;
    if(reload)begin ready<=0;st<=BOOT;end
    else if(save)begin ready<=0;
     if(locked||failed||(&generation)||(!valid&&blank!=3))st<=FAULT;
     else if(valid&&current==restored)st<=IDLE;
     else begin slot<=valid ? !active : 0;data<=current;gen<=generation+1'b1;writing<=1;wi<=0;off<=0;crc<=16'hffff;st<=CRC;end
    end
   end
   WRITE:begin
    case(wi)
     0:begin num<=0;tx<={192'b0,MAGIC};end
     1:begin num<=1;tx<=data[255:0];end
     2:begin num<=2;tx<=data[511:256];end
     3:begin num<=3;tx<=data[767:512];end
     4:begin num<=4;tx<=data[1023:768];end
     default:begin num<=0;tx<=sealed;end
    endcase
    go<=1;st<=WWAIT;
   end
   WWAIT:if(done)begin if(bad)st<=FAULT;else begin pause_count<=WAIT_CYCLES;st<=SETTLE;end end
   SETTLE:if(pause_count!=0)pause_count<=pause_count-1'b1;else begin writing<=0;st<=VERIFY;end
   VERIFY:begin go<=1;st<=VWAIT;end
   VWAIT:if(done)begin
    if(bad||rx!=tx)st<=FAULT;
    else if(wi==5)begin valid<=1;active<=slot;generation<=gen;restored<=data;good[slot]<=1;blank[slot]<=0;st<=IDLE;end
    else begin wi<=wi+1'b1;writing<=1;st<=WRITE;end
   end
   FAULT:begin failed<=1;writing<=0;st<=IDLE;end
   default:st<=BOOT;
  endcase
 end
endmodule
`default_nettype wire
