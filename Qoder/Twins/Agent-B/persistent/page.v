`timescale 1ns/1ps
`default_nettype none
// AT24C64 only, A0..A2 grounded, open drain, 100kHz. Each transaction is one aligned 32-byte page.
module page #(parameter integer QUARTER=125)(input wire clk,rst,go,wr,input wire [3:0] index,
 input wire [255:0] tx,output reg [255:0] rx, output reg done,err,inout wire scl,sda);
 reg pull_scl,pull_sda;
 assign scl=pull_scl?1'b0:1'bz;
 assign sda=pull_sda?1'b0:1'bz;
 reg [1:0] sc,sd;
 always @(posedge clk)begin sc<={sc[0],scl};sd<={sd[0],sda};end
 reg [15:0] div,stretch;
 reg [4:0] st;
 reg [7:0] sh;
 reg [3:0] bitno;
 reg [4:0] addr;
 reg [2:0] part;
 wire [7:0] page_id=8'hf6+{4'b0,index}; // 0x1ec0..0x1fff only
 wire reading=part==4;
 localparam IDLE=0,START=1,STARTLOW=2,SETUP=3,RISE=4,SAMPLE=5,FALL=6,ACKSET=7,ACKHIGH=8,ACKREAD=9,ACKLOW=10,NEXT=11,RELEASE=12,RESTART=13,STOP0=14,STOP1=15,STOP2=16,ENDTX=17;
 always @(posedge clk) begin
  done<=0;
  if(rst)begin st<=IDLE;pull_scl<=0;pull_sda<=0;div<=0;err<=0;stretch<=0;end
  else if(st==IDLE)begin
   div<=0;stretch<=0;
   if(go)begin
    err<=0;addr<=0;bitno<=0;part<=0;sh<=8'ha0;
    if(index>9||!sc[1]||!sd[1])begin done<=1;err<=1;end
    else begin st<=START;div<=QUARTER-1;end
   end
  end else if(div!=0)div<=div-1'b1;
  else if(!pull_scl&&!sc[1]&&stretch!=16'hffff)stretch<=stretch+1'b1;
  else if(stretch==16'hffff)begin err<=1;done<=1;st<=IDLE;pull_sda<=0;pull_scl<=0;end
  else begin
   div<=QUARTER-1;stretch<=0;
   case(st)
    START:begin pull_sda<=1;st<=STARTLOW;end
    STARTLOW:begin pull_scl<=1;st<=SETUP;end
    SETUP:begin pull_sda<=!reading&&!sh[7];st<=RISE;end
    RISE:begin pull_scl<=0;st<=SAMPLE;end
    SAMPLE:begin sh<={sh[6:0],sd[1]};st<=FALL;end
    FALL:begin pull_scl<=1;bitno<=bitno+1'b1;st<=bitno==7?ACKSET:SETUP;end
    ACKSET:begin pull_sda<=reading&&addr!=31;st<=ACKHIGH;end
    ACKHIGH:begin pull_scl<=0;st<=ACKREAD;end
    ACKREAD:begin if(!reading&&sd[1])err<=1;st<=ACKLOW;end
    ACKLOW:begin pull_scl<=1;st<=NEXT;end
    NEXT:begin
     bitno<=0;st<=SETUP;
     if(err)st<=STOP0;
     else case(part)
      0:begin sh<={3'b0,page_id[7:3]};part<=1;end
      1:begin sh<={page_id[2:0],5'b0};part<=2;end
      2:if(wr)begin part<=5;sh<=tx[7:0];end else begin part<=3;st<=RELEASE;end
      3:begin part<=4;sh<=0;end
      4:begin rx[addr*8+:8]<=sh;addr<=addr+1'b1;if(addr==31)st<=STOP0;end
      5:begin addr<=addr+1'b1;if(addr==31)st<=STOP0;else sh<=tx[(addr+1)*8+:8];end
      default:begin err<=1;st<=STOP0;end
     endcase
    end
    RELEASE:begin pull_sda<=0;st<=RESTART;end
    RESTART:begin pull_scl<=0;sh<=8'ha1;st<=START;end
    STOP0:begin pull_sda<=1;st<=STOP1;end
    STOP1:begin pull_scl<=0;st<=STOP2;end
    STOP2:begin pull_sda<=0;st<=ENDTX;end
    ENDTX:begin done<=1;st<=IDLE;end
    default:begin st<=IDLE;err<=1;done<=1;pull_sda<=0;pull_scl<=0;end
   endcase
  end
 end
endmodule
`default_nettype wire
