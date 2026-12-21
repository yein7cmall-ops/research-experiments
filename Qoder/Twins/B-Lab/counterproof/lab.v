`timescale 1ns/1ps
`default_nettype none
// Independent B-Lab: host frames 69 96 op seq 11 bytes xor, no TWP2 opcodes or EEPROM pins.
module lab #(parameter integer CPB=434)(input wire clk,reset_n,uart_rx,output wire uart_tx);
 reg [2:0] sync;reg [7:0] por;
 always @(posedge clk or negedge reset_n)if(!reset_n)sync<=7;else sync<={sync[1:0],1'b0};
 always @(posedge clk)if(sync[2])por<=0;else if(!(&por))por<=por+1'b1;
 wire rst=sync[2]||!(&por);
 reg [1:0] rx; reg [15:0] tick;reg [3:0] bitno;reg [7:0] data;reg valid;
 always @(posedge clk) begin
  rx<={rx[0],uart_rx};valid<=0;
  if(rst)begin bitno<=0;tick<=0;data<=0;rx<=3;end
  else if(bitno==0)begin if(!rx[1])begin tick<=CPB/2-1;bitno<=1;end end
  else if(tick!=0)tick<=tick-1'b1;
  else begin
   tick<=CPB-1;
   if(bitno==1)bitno<=rx[1]?0:2;
   else if(bitno==10)begin valid<=rx[1];bitno<=0;end
   else begin data<={rx[1],data[7:1]};bitno<=bitno+1'b1;end
  end
 end
 reg [3:0] pos;reg [7:0] op,seqno,check;reg [87:0] packet;reg [18:0] timeout;
 reg start,pending;wire busy,done,rdone,cdone;
 wire [127:0] result,normal,scan;
 wire search=op==5;
 assign result=search?scan:normal;
 assign done=search?cdone:rdone;
 counter structural(.clk(clk),.rst(rst),.start(start),.cmd(op),.packet(packet),.done(cdone),.result(scan));
 relation core(.clk(clk),.rst(rst),.start(start&&!search),.cmd(op),.packet(packet),.done(rdone),.result(normal));
 trace_uart #(.CLKS_PER_BIT(CPB)) tx(.clk(clk),.rst(rst),.start(done),.payload({result,check,seqno,op,40'h3242414c42}),.busy(busy),.tx(uart_tx));
 always @(posedge clk)begin
  start<=0;
  if(rst)begin pos<=0;check<=0;pending<=0;timeout<=0;op<=0;seqno<=0;packet<=0;end
  else if(done)pending<=0;
  else if(valid&&!busy&&!pending)begin
   pos<=pos+1'b1;timeout<=0;
   if(pos!=15)check<=check^data;
   case(pos)
    0:begin pos<=(data==8'h69) ? 1 : 0;check<=data;end
    1:if(data!=8'h96)pos<=0;
    2:op<=data;
    3:seqno<=data;
    15:begin pos<=0;if(check==data)begin pending<=1;start<=1;end end
    default:packet<={data,packet[87:8]};
   endcase
  end else if(pos!=0)begin if(&timeout)pos<=0;else timeout<=timeout+1'b1;end
 end
endmodule
`default_nettype wire
