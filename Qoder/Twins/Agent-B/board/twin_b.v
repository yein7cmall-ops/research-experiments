`timescale 1ns/1ps
`default_nettype none
// PG2L200H. 50 MHz, 115200 8N1. Only concept flags cross the link, never personal text.
module twin_b #(parameter integer CPB=434)(input wire clk, input wire reset_n,input wire uart_rx, output wire uart_tx);
 reg [2:0] sync;
 always @(posedge clk or negedge reset_n) if(!reset_n) sync<=7;else sync<={sync[1:0],1'b0};
 wire rst=sync[2];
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
 // D7 3C op seq low high xor(all preceding); 0=identify,1=read,2=associate,3=weaken,4=clear.
 reg [2:0] pos;reg [7:0] op,seqno,check;reg [15:0] flags;reg [17:0] timeout;
 reg [4:0] stage;wire busy;reg launch;wire [127:0] times;
 wire [191:0] payload={times,flags,seqno,op,32'h31425754};
 trace_uart #(.CLKS_PER_BIT(CPB)) tx(.clk(clk),.rst(rst),.start(launch),.payload(payload),.busy(busy),.tx(uart_tx));
 always @(posedge clk) begin
  launch<=0;
  if(rst)begin stage<=0;pos<=0;op<=0;flags<=0;seqno<=0;timeout<=0;check<=0;end
  else if(stage!=0)begin
   if(stage==18)begin launch<=1;stage<=0;end else stage<=stage+1'b1;
  end else if(valid&&!busy&&!launch)begin
   timeout<=0;check<=check^data;
   case(pos)
    0:begin pos<=(data==8'hd7) ? 1 : 0;check<=data;end
    1:pos<=(data==8'h3c) ? 2 : 0;
    2:begin op<=data;pos<=3;end
    3:begin seqno<=data;pos<=4;end
    4:begin flags[7:0]<=data;pos<=5;end
    5:begin flags[15:8]<=data;pos<=6;end
    default:begin pos<=0;if(data==check&&op<=4)stage<=1;end
   endcase
  end else if(pos!=0)begin if(timeout==18'h3ffff)pos<=0;else timeout<=timeout+1'b1;end
 end
 wire [3:0] src=stage[3:0]-4'd2;
 genvar i,k;
 generate for(i=0;i<16;i=i+1) begin: cellbank
  wire [3:0] syn [0:15];
  for(k=0;k<16;k=k+1)begin: link
   if(i==k)begin assign syn[k]=0;end
   else begin
    reg [3:0] weight;
    always @(posedge clk)begin
     if(rst||(stage==1&&op==4))weight<=0;
     else if(stage==1&&flags[i]&&flags[k])begin
      if(op==2&&weight!=15)weight<=weight+1'b1;
      if(op==3&&weight!=0)weight<=weight-1'b1;
     end
    end
    assign syn[k]=weight;
   end
  end
  reg [5:0] drive;
  wire [6:0] next_drive={1'b0,drive}+{3'b0,syn[src]};
  always @(posedge clk)begin
   if(rst)drive<=6'd8;
   else if(stage==1)drive<=flags[i]?6'd21:6'd8;
   else if(stage>=2&&stage<=17&&flags[src]) drive<=next_drive>40?6'd40:next_drive[5:0];
  end
  hh_latency hh(.drive(drive),.latency(times[i*8+:8]));
 end endgenerate
endmodule
`default_nettype wire
